# -*- coding: utf-8 -*-
r"""本地模型后端适配器（P3 接口契约，零依赖，默认不联网）。

控制器 length_decoder.LengthController 与生成器解耦；本文件定义把
本地模型（qwen2.5:7b / Ollama）接到控制器上的唯一接口。

设计要点（第一性原理）：
1. 控制器只吃 count()，不关心文本从哪来 → 后端可替换。
2. token 级口径必须由后端提供真实 token 数，禁止用字符数冒充。
   Ollama /api/generate 返回 eval_count 即为输出 token 数，可作 counter。
3. logprobs 仅用于「可选增强」：Ollama 只返回已生成 token 的 logprobs，
   不支持逐 token 注入干预，因此不能实现 LenVM 式 value-guided 解码。
4. 断网/服务不可达时 fail-closed，不伪造正文、不伪造计数。

本文件默认不发起网络请求；只有显式调用 generate() 且传入 endpoint 才联网。
"""
from __future__ import unicode_literals

import io
import json
import urllib.request

import length_decoder as ld
import safe_url

DEFAULT_ENDPOINT = "http://127.0.0.1:11434/api/generate"


def token_counter_from_response(resp):
    """从 Ollama 响应提取输出 token 数；缺失则 fail-closed。"""
    n = resp.get("eval_count") if isinstance(resp, dict) else None
    if not isinstance(n, int) or n < 0:
        raise ld.LengthControlError(
            "后端未返回合法 eval_count，无法做 token 级计数；"
            "禁止用字符数冒充 token 数")
    return n


def call_ollama(prompt, model, endpoint=DEFAULT_ENDPOINT,
                num_predict=512, timeout=180, num_ctx=8192, keep_alive=None):
    """调用 Ollama 生成一段；返回 (text, resp)。失败抛 LengthControlError。

    参数回退（C036）：num_ctx 恢复 8192、keep_alive 默认 None（不写该字段，
    走 Ollama 默认 5m），即 C035 之前的原始行为。理由：降参仅省 0.2GB，
    却使 P3 严格容差带命中率由 4/4 降到 2/3，收益不抵风险。两者仍可
    被调用方显式覆盖，但不因换参而放宽长度判定阈值。
    """
    body = {
        "model": model, "prompt": prompt, "stream": False,
        "options": {"num_predict": num_predict, "num_ctx": num_ctx},
    }
    if keep_alive is not None:
        body["keep_alive"] = keep_alive
    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        endpoint, data=payload, headers={"Content-Type": "application/json"})
    try:
        with safe_url.safe_urlopen(req, timeout=timeout) as r:
            resp = json.loads(r.read().decode("utf-8"))
    except Exception as ex:
        raise ld.LengthControlError("本地模型调用失败: %s" % ex)
    text = (resp.get("response") or "").strip()
    if not text:
        raise ld.LengthControlError("本地模型返回空响应，fail-closed")
    return text, resp


def build_prompt(controller, index, ctx=None):
    """把控制器预算转成本地模型提示词；ctx 为可选的场景上下文。"""
    b = controller.budget_for(index)
    parts = [
        ctx or "",
        "写一段小说正文，约%d字（字符口径）。" % b["budget"],
        "此前已写%d字，距目标还差%d字。" % (controller.total, b["remaining"]),
        "只输出正文，不要标题、编号、解释；在场景自然收束处停笔，"
        "不要总结、不要提前结束全文。",
    ]
    return "\n".join(x for x in parts if x)


def run_local(target, model, segments, build_ctx=None, params=None,
              endpoint=DEFAULT_ENDPOINT, out_fp=None):
    """完整闭环：逐段调用本地模型 → 观测 → 修正 → 判定。

    默认 count_mode=char（本地字符计数，零后端依赖）。
    若需 token 口径，调用方应在 params 中设 count_mode=token 并提供
    counter；由于 Ollama 是「整段返回后」才给 eval_count，token 口径只能
    做事后统计，无法在生成中逐 token 干预——这是与 LenVM 的本质差异。
    """
    p = dict(params or {})
    p.setdefault("segments", segments)
    c = ld.LengthController(target, p)
    records = []
    for i in range(c.segments):
        if c.status != "running":
            break
        prompt = build_prompt(c, i, build_ctx(i) if build_ctx else None)
        text, resp = call_ollama(prompt, model, endpoint=endpoint)
        row = c.observe(i, text)
        row["prompt_tokens"] = resp.get("prompt_eval_count", 0)
        row["completion_tokens"] = resp.get("eval_count", 0)
        records.append(row)
    v = c.verdict()
    v["remaining_monotone"] = c.remaining_monotone
    v["budget_stable"] = c.budget_stable
    v["records"] = records
    v["model"] = model
    if out_fp:
        with io.open(out_fp, "w", encoding="utf-8") as f:
            f.write(json.dumps(v, ensure_ascii=False, indent=2))
    return v
