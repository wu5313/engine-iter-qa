# -*- coding: utf-8 -*-
"""llm.py — 模型适配层

运行模式（config.json meta.mode）：
- "workbuddy"（默认）：engine 不直接调外部 API——专家的语义检查以"任务包"形式输出，
  由 WorkBuddy 会话内的大模型执行后回填。规则专家不依赖任何模型，独立成立。
- "api"：openai 兼容端点直调（填好 model_tiers 后自动启用）。

选型说明（方法论/01、03）：同 1M 窗口不同模型边际能力不同，
选型维度 = 有效窗口 / 多跳检索 / 指令跟随密度 / 中文压缩率 / 成本延迟。
缓存友好：消息构造按"稳定 system 前缀 + 动态 user"分离，命中 Prompt Caching。
"""
import argparse
import hashlib
import json
import math
import os
import re
import sys
import urllib.parse
import urllib.request


# 语义检查任务包独立子目录名。任务包是「写给检查者的指令」，可能含剧透；
# 与「给作者的产出」（质检报告、生成指导）混放容易被误读，也挡不住写正文的会话读到。
TASK_SUBDIR = "质检任务"


# 字段级剧透锁：即使整行 known，这些字段也属于作者私藏。
# 与 ledger.GENERATION_DROP 同口径，在此重复声明避免循环 import。
DROP_FIELDS = {"作者私藏过往", "不可逆点", "终点状态", "副本章范围",
               "下一阶段标志", "允许下一阶段章"}

# 剧透标记键（统一小写）：判定时先 str(k).strip().lower() 规范化，
# 容忍键名带空格与大小写变体（" 可见性 " / "Visibility"）。
SPOILER_KEYS = {"可见性", "visibility"}

# 遍历节点预算（可调）：超过即 fail-closed 返回 True——宁可多挂一条剧透横幅，
# 也绝不静默漏报。这是防御性资源上限，不是递归深度截断；迭代遍历本身无深度限制。
MAX_SPOILER_NODES = 100000


# ---------- WorkBuddy 代理账单 ----------
# WorkBuddy 会话不回传逐次 token，也按「积分」扣费（如 10 元 200 积分 = 0.05 元/积分）。
# 因此先把字符数估成代理 token，再按 credits_per_1k_tokens 估成积分，最后折金额。
# status=proxy 明确区别于 API 的 usage 精确统计；积分为 0 时只记用量，不伪造金额。
BILLING_DEFAULTS = {
    "enabled": True,
    "currency": "CNY",
    "cny_per_credit": 0.05,
    "credits_per_1k_tokens": 1.0,
    "prompt_chars_per_token": 1.5,
    "completion_chars_per_token": 1.5,
    "result_suffix": ".result.md",
}
RESULT_PREFIX_RE = re.compile(r"^task_C(\d+)_(.+)$")

# 进程内已记账输入键索引。has_note 每次都全表扫描 cost_ledger.csv，批量落任务包时
# 是 O(n²) 磁盘 I/O（2500 章回放实测约 9x 退化）。首次访问某账本时一次性建索引，
# 之后 O(1) 命中；新进程仍从磁盘重建，跨进程幂等语义不变。
_BILLING_INPUT_KEYS = {}
_INPUT_KEY_RE = re.compile(r"(input=[^;]+;sha=[0-9a-f]{12})")


def _billing_input_keys(ledger):
    keys = _BILLING_INPUT_KEYS.get(ledger)
    if keys is None:
        import cost_ledger
        keys = set()
        for r in cost_ledger.rows(ledger):
            m = _INPUT_KEY_RE.search(str(r.get("note", "") or ""))
            if m:
                keys.add(m.group(1))
        _BILLING_INPUT_KEYS[ledger] = keys
    return keys


def billing_config(cfg=None):
    """读取 workbuddy_billing；缺省值写死在代码，配置缺失也能安全记账。"""
    b = dict(BILLING_DEFAULTS)
    b.update((cfg or {}).get("workbuddy_billing") or {})
    b["enabled"] = bool(b.get("enabled"))
    b["currency"] = str(b.get("currency") or "unknown")
    b["result_suffix"] = str(b.get("result_suffix") or ".result.md")
    for k in ("prompt_chars_per_token", "completion_chars_per_token"):
        b[k] = max(0.1, float(b.get(k) or BILLING_DEFAULTS[k]))
    b["credits_per_1k_tokens"] = max(
        0.0, float(b.get("credits_per_1k_tokens") or 0))
    b["cny_per_credit"] = max(0.0, float(b.get("cny_per_credit") or 0))
    return b


def _tokens_from_chars(chars, chars_per_token):
    return int(math.ceil(max(0, int(chars or 0)) / max(0.1, float(chars_per_token or 1.5))))


def _credits_from_tokens(tokens, credits_per_1k_tokens):
    """代理 token → 估算积分；平台按积分扣，故用 ceil 保守不低估。"""
    rate = max(0.0, float(credits_per_1k_tokens or 0))
    if rate <= 0:
        return 0
    return int(math.ceil(max(0, int(tokens or 0)) / 1000.0 * rate))


def _file_sha(text):
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:12]


def record_workbuddy_input(fp, cfg=None, chapter_no=0,
                           module="workbuddy.task", note="",
                           cost_out_dir=None):
    """任务包输入落代理账；按 文件名+内容hash 幂等，重复运行不重复计费。

    cost_out_dir 为成本账本目录；分支隔离时调用方须传 scope 后的目录，
    否则账单落在未 scope 的 out/，与调度器/dashboard 读取的分支账本分裂。
    """
    b = billing_config(cfg)
    if not b["enabled"] or not fp or not os.path.exists(fp):
        return None
    import cost_ledger
    with open(fp, encoding="utf-8-sig") as f:
        text = f.read()
    out_dir = cost_out_dir or os.path.dirname(os.path.dirname(os.path.abspath(fp)))
    ledger = os.path.join(out_dir, "cost_ledger.csv")
    key = "input=%s;sha=%s" % (os.path.basename(fp), _file_sha(text))
    keys = _billing_input_keys(ledger)
    if key in keys:
        return None
    extra = (";%s" % note) if note else ""
    pt = _tokens_from_chars(len(text), b["prompt_chars_per_token"])
    row = cost_ledger.record_workbuddy(
        ledger, chapter_no=chapter_no, module=module,
        prompt_tokens=pt, completion_tokens=0,
        credits=_credits_from_tokens(pt, b["credits_per_1k_tokens"]),
        cny_per_credit=b["cny_per_credit"],
        currency=b["currency"], note=key + extra)
    keys.add(key)
    return row


def record_workbuddy_results(out_dir, cfg=None, chapter_no=None,
                            cost_out_dir=None):
    """扫描 WorkBuddy 回填结论并记录输出代理账。

    约定：结论文件与任务包同目录，命名为 task_C008_E3.result.md；
    仅扫该后缀，不把任务包、报告或人工草稿误计为模型输出。
    cost_out_dir 为成本账本目录（分支隔离时由调用方传 scope 后的目录）。
    """
    b = billing_config(cfg)
    res = {"scanned": 0, "recorded": 0, "skipped": 0, "files": []}
    if not b["enabled"]:
        return res
    task_dir = os.path.join(out_dir or ".", TASK_SUBDIR)
    if not os.path.isdir(task_dir):
        return res
    import cost_ledger
    ledger = os.path.join(cost_out_dir or out_dir or ".", "cost_ledger.csv")
    suffix = b["result_suffix"]
    for fn in sorted(os.listdir(task_dir)):
        if not fn.endswith(suffix):
            continue
        stem = fn[:-len(suffix)] if suffix else fn
        m = RESULT_PREFIX_RE.match(stem)
        if not m:
            continue
        ch = int(m.group(1))
        expert = m.group(2)
        if chapter_no is not None and ch != int(chapter_no):
            continue
        fp = os.path.join(task_dir, fn)
        if not os.path.isfile(fp):
            continue
        with open(fp, encoding="utf-8-sig") as f:
            text = f.read()
        if not text.strip():
            continue
        res["scanned"] += 1
        key = "result=%s;sha=%s" % (fn, _file_sha(text))
        if cost_ledger.has_note(ledger, "workbuddy.result", key):
            res["skipped"] += 1
            continue
        ct = _tokens_from_chars(len(text), b["completion_chars_per_token"])
        cost_ledger.record_workbuddy(
            ledger, chapter_no=ch, module="workbuddy.result",
            prompt_tokens=0, completion_tokens=ct,
            credits=_credits_from_tokens(ct, b["credits_per_1k_tokens"]),
            cny_per_credit=b["cny_per_credit"],
            currency=b["currency"], note="expert=%s;%s" % (expert, key))
        res["recorded"] += 1
        res["files"].append(fn)
    return res


def has_spoiler(obj, depth=0):
    """检测注入数据里是否含 hidden（剧透）记录。

    检查类任务必须看得到终点状态才能判断「本章是否朝终点走」，
    所以不能过滤 hidden；但任务包会落盘，作者本人看到即剧透。
    处理方式是在包内显式标注，而不是删数据。

    显式栈迭代遍历：depth 仅为兼容旧调用方保留，不再是截断上限。
    旧实现的 `if depth > 6: return False` 会让 7 层以上的 hidden 静默漏报，
    已移除。节点数超过 MAX_SPOILER_NODES 时 fail-closed 返回 True。
    """
    stack = [obj]
    visited = 0
    while stack:
        node = stack.pop()
        visited += 1
        if visited > MAX_SPOILER_NODES:
            # 预算耗尽即无法证明「无剧透」：fail-closed，绝不静默漏报。
            return True
        if isinstance(node, dict):
            for k, v in node.items():
                if (str(k).strip().lower() in SPOILER_KEYS
                        and str(v).strip().lower() == "hidden"):
                    return True
                # 字段级私藏不由 has_spoiler 判定：检查类任务按设计需要看到终点状态
                # （E10），加横幅反而会造成「无 hidden 却报警」的噪音。
                # 真正的防泄漏在产出侧：E6 注入前剥离 GENERATION_DROP 字段。
                stack.append(v)
        elif isinstance(node, (list, tuple)):
            stack.extend(node)
    return False


def _fit_json(obj, limit=8000):
    """按结构裁剪到预算内：整条记录地删，绝不对 JSON 字符串切片。"""
    import copy
    data = copy.deepcopy(obj)
    size = lambda d: len(json.dumps(d, ensure_ascii=False))
    if size(data) <= limit:
        return json.dumps(data, ensure_ascii=False)
    data["_truncated"] = True
    while size(data) > limit:
        lists = [(k, v) for k, v in data.items() if isinstance(v, list) and v]
        if lists:
            lists[0][1].pop()
            continue
        keys = [k for k in data if k != "_truncated"]
        if not keys:
            break
        data.pop(keys[-1])
    return json.dumps(data, ensure_ascii=False)


def _fill_prompt(template, data_json, body):
    """按占位符顺序填充：第 1 个 %s = 台账 JSON，第 2 个 %s = 正文。
    兼容单 %s 模板；不使用 % 运算符（双 %s 时曾抛 TypeError，导致任务包原样输出未填充）。"""
    tpl = template or ""
    if "%s" not in tpl:
        # 静默不注入是最危险的失效：任务包照常生成，检查者却拿不到台账依据。
        # 必须在任务包正文和终端同时留痕，提示配置作者补占位符。
        msg = "[警告] 该专家 prompt 缺少 %s 占位符，台账数据未注入；请在 config 的 prompt 中补 %s。"
        print(msg, file=sys.stderr)
        return msg + "\n\n" + tpl
    data_str = _fit_json(data_json, 8000)
    # 必须按「原始模板」切分拼接，绝不在注入后的文本里再找 %s：
    # 台账 JSON 自身可能含字面 %s（人物备注、台词等），回填后再 replace
    # 会把数据里的 %s 当正文占位符替换——既损坏台账依据，又让真正的正文
    # 占位符原样留在任务包里，检查者拿到的包少了正文，属静默契约破裂。
    parts = tpl.split("%s")
    out = parts[0] + data_str
    if len(parts) >= 3:
        out += parts[1] + body[:8000]
        # 第 3 个及以后的占位符保持原样（既有行为：只注入数据+正文两路）。
        # 末尾按 [分隔符] 逐段拼回，不能遍历 parts[2:]——模板以 %s 结尾时
        # 最后一段是空串，会多拼出一个字面 %s。
        for i in range(2, len(parts) - 1):
            out += parts[i] + "%s"
        out += parts[-1]
    else:
        out += parts[1]
    return out


class LLMClient:
    def __init__(self, cfg, out_dir=None, cost_out_dir=None):
        self.cfg = cfg
        self.mode = (cfg.get("meta") or {}).get("mode", "workbuddy")
        self.tiers = cfg.get("model_tiers", {})
        self.out_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
        # 成本账本目录可与任务包目录分离：非 main 分支下调度器把账本写入
        # <out>/branches/<id>/，而任务包仍在 <out>/质检任务/。
        self.cost_out_dir = cost_out_dir or self.out_dir
        os.makedirs(self.out_dir, exist_ok=True)
        self.api_ready = self.mode == "api" and any(
            t.get("base_url") and t.get("api_key") for t in self.tiers.values() if isinstance(t, dict))
        # dry_run：语义检查未就位（workbuddy 模式待会话执行 / api 模式未配 key）
        self.dry_run = not self.api_ready
        # 本会话产出的含剧透任务包，供调用方在结束前统一提示
        self.spoiler_files = []

    # ---------- 档位 ----------
    def tier_for(self, expert_code):
        """专家 → 模型档位。

        注意 config 里有两个容易混淆的字段：
        - `tier`：专家类型，取值 rule（纯规则）/ rule+llm（规则+语义）——不是模型档位
        - `model_tier`：模型档位，可选 light / standard / reasoning

        早期只按硬编码映射，config 里的声明永不生效；后又误把 `tier` 当档位读，
        因取值不在 model_tiers 里而静默回退。现在按 model_tier → tier 类型 → 旧默认三级判定。
        """
        meta = self.cfg.get("experts", {}).get(expert_code) or {}
        tiers = self.cfg.get("model_tiers") or {}
        declared = (meta.get("model_tier") or "").strip()
        if declared and declared in tiers:
            return declared
        kind = (meta.get("tier") or "").strip()
        if kind == "rule":
            return "light"          # 纯规则专家，不需要强模型
        if kind in ("rule+llm", "llm"):
            return "standard"
        if expert_code in ("E6", "E7", "E8", "E9", "E10"):
            return "standard"
        return "light"

    def tier_ready(self, tier):
        if self.mode != "api":
            return False
        t = self.tiers.get(tier) or {}
        return bool(t.get("base_url") and t.get("api_key"))

    # ---------- WorkBuddy 模式：任务包 ----------
    def workbuddy_task(self, expert_code, expert_name, prompt_tpl, data_json, body, ctx):
        """把语义检查封装为任务包文件，由 WorkBuddy 会话内大模型执行后回填。"""
        fn = "task_C%03d_%s.md" % (ctx.get("chapter_no", 0), expert_code)
        task_dir = os.path.join(self.out_dir, TASK_SUBDIR)
        os.makedirs(task_dir, exist_ok=True)
        fp = os.path.join(task_dir, fn)
        prompt_filled = _fill_prompt(prompt_tpl, data_json, body)
        tier = self.tier_for(expert_code)
        tier_cfg = (self.cfg.get("model_tiers") or {}).get(tier) or {}
        body_clip = body[:8000]
        pack = [
            "# WorkBuddy 语义检查任务包 · 第 %d 章 · %s（%s）" % (
                ctx.get("chapter_no", 0), expert_code, expert_name),
            "",
        ]
        if len(body or "") > 8000:
            pack.append("> ⚠ 正文原文共 %d 字，本包仅含前 8000 字（已截断），"
                        "后续内容未纳入本次检查。" % len(body or ""))
        pack += [
            "> 执行者：WorkBuddy 会话大模型 ｜ 输出格式：JSON 数组 [{severity,title,detail,evidence}]，无问题输出 []",
            "> severity：critical（拦截发布）/ warning / info。证据必须引用原文位置或台账行（可证伪原则）。",
            "> 建议档位：**%s**（%s）｜ 上下文预算 %s tokens" % (
                tier, tier_cfg.get("model") or "会话默认",
                tier_cfg.get("max_context_tokens", "未配置")),
            "> 存放位置：`%s/`（与质检报告、生成指导物理隔离，避免写正文时误读剧透）" % TASK_SUBDIR,
            "",
            "## 检查指令",
            "",
            prompt_filled,
            "",
            "## 章纲",
            "",
            ctx.get("outline", "（无）"),
            "",
            "## 正文",
            "",
            body_clip,
        ]
        # 含剧透时在顶部显式警示（不删数据，否则检查失去依据）
        if has_spoiler(data_json):
            pack.insert(3, "> ⚠ **本包含剧透**（台账中 `可见性=hidden` 的记录，如成长线终点、"
                           "反派真身）——仅供质检判断，勿与写正文的会话共用同一上下文。")
            self.spoiler_files.append(fp)
        text = "\n".join(pack)
        with open(fp, "w", encoding="utf-8") as f:
            f.write(text)
        try:
            record_workbuddy_input(
                fp, self.cfg, int(ctx.get("chapter_no", 0) or 0),
                module="workbuddy.task", note="expert=%s" % expert_code,
                cost_out_dir=self.cost_out_dir)
        except Exception as ex:
            print("[账单] WorkBuddy 任务包输入记账失败（显式上报）：%s" % ex,
                  file=sys.stderr)
        return fp

    # ---------- API 模式 ----------
    def chat(self, tier, system, user, temperature=0.2, max_tokens=2000,
             response_json=False, batch=False, chapter_no=0):
        """openai 兼容调用。batch=True 标记批量计费意图；response_json=True 启用端点结构化输出。"""
        t = self.tiers.get(tier) or {}
        if not self.tier_ready(tier):
            return None
        payload = {
            "model": t.get("model", ""),
            "messages": [
                # 缓存友好：system 承载稳定前缀（规则/词典），user 承载动态正文
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_json:
            payload["response_format"] = {"type": "json_object"}
        if batch:
            payload.setdefault("metadata", {})["usage_tier"] = "batch"
        base_url = (t.get("base_url") or "").rstrip("/")
        # 只允许真实 HTTP(S) 端点；file:// 或自定义 scheme 不得被带入 urlopen。
        if urllib.parse.urlparse(base_url).scheme not in ("http", "https"):
            return None
        req = urllib.request.Request(
            base_url + "/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + t["api_key"]},
        )
        try:
            # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
            resp = urllib.request.urlopen(req, timeout=120)  # nosec B310 - scheme 已校验
            data = json.loads(resp.read().decode("utf-8", "ignore"))
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage") or {}
            try:
                import cost_ledger
                cost_ledger.record_usage(
                    os.path.join(self.out_dir, "cost_ledger.csv"),
                    chapter_no=chapter_no, tier=tier,
                    model=t.get("model", ""), usage=usage,
                    prompt_price=t.get("prompt_price_per_1k", 0),
                    completion_price=t.get("completion_price_per_1k", 0),
                    status="ok" if usage else "usage_not_reported")
            except Exception as ex:
                print("[API] usage 记录失败（显式上报）：%s" % ex, file=sys.stderr)
            return content
        except Exception as ex:
            # API 直调路径不得静默吞错：stderr 留可诊断日志，enhance() 再转 finding。
            print("[API] 语义接口调用失败：%s" % ex, file=sys.stderr)
            return None

    def enhance(self, expert_code, prompt_tpl, data_json, body, ctx):
        """规则专家的语义增强通道。workbuddy 模式生成任务包（返回占位发现）；api 模式直调。"""
        expert_name = (self.cfg.get("experts", {}).get(expert_code) or {}).get("name", expert_code)
        if self.mode == "workbuddy" or not self.tier_ready(self.tier_for(expert_code)):
            fp = self.workbuddy_task(expert_code, expert_name, prompt_tpl, data_json, body, ctx)
            return [{"expert": expert_code, "severity": "info",
                     "title": "语义检查已生成任务包（WorkBuddy 会话执行）",
                     "detail": "由会话大模型执行 %s 后回填结论" % os.path.basename(fp),
                     "evidence": fp}]
        sys_p = ("你是网文连载质检流水线中的%s专家。只报告问题并给出证据。"
                 "输出 JSON 数组 [{severity,title,detail,evidence}]，无问题输出 []。"
                 "severity：critical=拦截发布/warning/info。证据必须引用原文位置或台账行。") % expert_name
        def _err(why):
            # 必须产出带「专家执行异常」字样的 finding，让 report.merge 的
            # 检测完整性保护生效——静默返回 [] 会被判成「通过」。
            return [{"expert": expert_code, "severity": "warning",
                     "title": "专家执行异常：语义接口%s" % why,
                     "detail": "本次语义检查未执行，结论不可作为放行依据", "evidence": ""}]

        out = self.chat(self.tier_for(expert_code), sys_p,
                        _fill_prompt(prompt_tpl, data_json, body),
                        response_json=True,
                        chapter_no=int(ctx.get("chapter_no", 0) or 0))
        if not out:
            return _err("无响应")
        try:
            m = out[out.find("["):out.rfind("]") + 1]
            arr = json.loads(m)
            return [{"expert": expert_code, "severity": a.get("severity", "info"),
                     "title": a.get("title", ""), "detail": a.get("detail", ""),
                     "evidence": a.get("evidence", "")} for a in arr if isinstance(a, dict)]
        except Exception:
            return _err("返回内容非合法 JSON")


def main():
    """CLI：WorkBuddy 回填结论账单登记（人工回填后运行，或由 run_pipeline 自动调用）。"""
    ap = argparse.ArgumentParser(description="WorkBuddy 账单代理估算")
    ap.add_argument("action", choices=["billing-results"])
    ap.add_argument("--out", required=True, help="运行产物目录（含 质检任务/）")
    ap.add_argument("--config", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "config.json"))
    ap.add_argument("--chapter-no", type=int, default=None)
    args = ap.parse_args()
    with open(args.config, encoding="utf-8-sig") as f:
        cfg = json.load(f)
    res = record_workbuddy_results(args.out, cfg, args.chapter_no)
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
