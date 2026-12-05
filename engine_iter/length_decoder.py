# -*- coding: utf-8 -*-
r"""分段长度控制解码器（LenVM 思想迁移，A/1.0，零依赖）。

不是 LenVM 复刻：不训练 value model，不改 logits。做的是确定性的
「预判剩余长度 → 分段预算 → 生成 → 观测 → 偏差修正 → 收敛/收束」闭环。

角色边界（第一性原理）：
  L1 本模块只产出预算与判定，绝不生成正文；
  L2 生成器由调用方注入（会话模型或本地模型），接口 generate(prompt, budget) -> str；
  L3 计数器由 count_mode 决定，char 本地确定性，token 必须由后端提供。

fail-closed：目标非法、生成器空响应、计数失败、预算非正，一律抛错或显式
标记失败，不伪造达标。token 口径无后端计数时拒绝运行，不用字符数冒充。
"""
from __future__ import unicode_literals

import math
import re

SENT_END = re.compile(r"[。！？!?](?:[”’』])?")
DEFAULT_PARAMS = {
    "tolerance": 0.05,
    "segments": 6,
    "alpha": 0.5,
    "hard_max_ratio": 1.10,
    "min_chunk": 20,
    "count_mode": "char",
}


class LengthControlError(ValueError):
    """目标、计数或预算非法；调用方必须显式处理，不得吞掉。"""


def count_chars(text):
    """字符计数：去首尾空白与换行，保留标点（标点占篇幅）。"""
    if text is None:
        raise LengthControlError("count_chars: text is None")
    return len(re.sub(r"\s+", "", text))


def truncate_at_sentence(text, limit):
    """在句末标点处收束，截断长度不超过 limit；无句末则硬切。

    引号感知：对白内的句号不能作为切点，否则会留下未闭合的引号
    （项目此前「引号保留」失效模式同源）。切点必须成对引号闭合。
    """
    s = text or ""
    if len(s) <= limit:
        return s, False
    cut = s[:limit]
    ends = list(SENT_END.finditer(cut))
    if ends:
        # 从后往前找第一个「切点之后引号成对」的候选
        for m in reversed(ends):
            pos = m.end()
            if pos < max(1, limit // 2):
                break
            prefix = cut[:pos]
            # 中英文引号都要成对：本项目正文既有 “ ” 也有 ASCII "，
            # 只查一种会漏判，留下未闭合的对白引号。
            quote_balanced = (
                prefix.count("\u201c") == prefix.count("\u201d")
                and prefix.count('"') % 2 == 0
            )
            if quote_balanced:
                return prefix, True
    return cut, True


class LengthController(object):
    """分段长度控制器。目标在创建时冻结，运行中改目标须新建实例。"""

    def __init__(self, target, params=None, counter=None):
        if not isinstance(target, int) or target <= 0:
            raise LengthControlError("target 必须为正整数，实际 %r" % (target,))
        self.target = target
        self.params = dict(DEFAULT_PARAMS)
        if params:
            unknown = set(params) - set(DEFAULT_PARAMS)
            if unknown:
                raise LengthControlError("未知参数: %s" % sorted(unknown))
            self.params.update(params)
        self._check_params()

        mode = self.params["count_mode"]
        if mode == "char":
            self.counter = counter or count_chars
        elif mode == "token":
            # token 级必须由调用方提供可验证的计数，不允许用字符数冒充
            if counter is None:
                raise LengthControlError(
                    "count_mode=token 必须注入 counter（后端 eval_count 或 logprobs）；"
                    "禁止用字符数冒充 token 数")
            self.counter = counter
        else:
            raise LengthControlError("count_mode 只能是 char 或 token")

        self.segments = int(self.params["segments"])
        if self.segments < 1:
            raise LengthControlError("segments 必须 >=1")
        # 目标冻结：后续 budget_for/observe 一律用 _frozen_target，
        # 外部改 self.target 不得改变预算语义（对抗式审查：test_14 捕获）
        self._frozen_target = target
        self.lo = int(math.floor(target * (1 - self.params["tolerance"])))
        self.hi = int(math.ceil(target * (1 + self.params["tolerance"])))
        self.hard_max = int(math.ceil(target * self.params["hard_max_ratio"]))
        self.initial_budget = int(round(float(target) / self.segments))
        self.trace = []
        self.total = 0
        self.status = "running"
        self._current_budget = None

    def _check_params(self):
        p = self.params
        tol = p["tolerance"]
        if not isinstance(tol, (int, float)) or not 0 < tol < 1:
            raise LengthControlError("tolerance 必须在 (0,1)，实际 %r" % (tol,))
        alpha = p["alpha"]
        if not isinstance(alpha, (int, float)) or not 0 <= alpha <= 1:
            raise LengthControlError("alpha 必须在 [0,1]，实际 %r" % (alpha,))
        if p["hard_max_ratio"] <= 1 + tol:
            raise LengthControlError("hard_max_ratio 必须大于 1+tolerance，否则与容差带冲突")
        if p["min_chunk"] < 1:
            raise LengthControlError("min_chunk 必须 >=1")
        if int(p["segments"]) != p["segments"] or p["segments"] < 1:
            raise LengthControlError("segments 必须为正整数")

    def budget_for(self, index):
        """返回第 index 段（0-based）的预算与状态。"""
        if self.status != "running":
            raise LengthControlError("控制器已结束（%s），不得继续申请预算" % self.status)
        if index < 0 or index >= self.segments:
            raise LengthControlError("段号越界: %d" % index)

        remaining = self._frozen_target - self.total
        left_segments = self.segments - index
        base = int(round(float(remaining) / left_segments))
        if base < self.params["min_chunk"]:
            base = self.params["min_chunk"]

        # 偏差修正：把历史累计偏差按 alpha 回填到下一段预算
        expected = self.initial_budget * index
        deviation = self.total - expected
        adjusted = int(round(base - self.params["alpha"] * deviation))
        adjusted = max(self.params["min_chunk"], adjusted)

        # 不得超过剩余硬上限
        headroom = max(0, self.hard_max - self.total)
        adjusted = min(adjusted, headroom) if headroom else adjusted
        self._current_budget = adjusted
        return {"index": index, "budget": adjusted, "remaining": remaining,
                "deviation": deviation, "base": base}

    def observe(self, index, text, truncated=False):
        """观测一段生成结果；text 空则 fail-closed。返回轨迹行。

        末段收束：最后一段若累加后超出容差上界 hi 但未越 hard_max，
        按句末标点截断到 hi，避免「只差几个字」的假失败。收束只在末段
        生效，前段不截断，以免破坏场景完整性。
        """
        if text is None or not text.strip():
            raise LengthControlError("第 %d 段生成器返回空，按 fail-closed 处理" % index)
        if (index == self.segments - 1 and self.status == "running"
                and self.counter(text) > max(0, self.hi - self.total)):
            allowance = max(0, self.hi - self.total)
            if self.params["count_mode"] == "char":
                text, clipped = truncate_at_sentence(text, allowance)
                truncated = truncated or clipped
        n = self.counter(text)
        if not isinstance(n, int) or n < 0:
            raise LengthControlError("第 %d 段计数非法: %r" % (index, n))
        self.total += n
        row = {"index": index, "observed": n, "cumulative": self.total,
               "remaining": self._frozen_target - self.total,
               "budget": self._current_budget,
               "truncated": truncated}
        self.trace.append(row)

        if self.total > self.hard_max:
            self.status = "over_limit"
        elif self.lo <= self.total <= self.hi:
            self.status = "converged"
        elif index >= self.segments - 1:
            self.status = "exhausted"
        return row

    def verdict(self):
        """返回最终判定；未结束不得调用。"""
        if self.status == "running":
            raise LengthControlError("控制器尚未结束，不能判定")
        return {"status": self.status, "target": self._frozen_target,
                "count_mode": self.params["count_mode"],
                "total": self.total, "lo": self.lo, "hi": self.hi,
                "hard_max": self.hard_max,
                "hit": self.status == "converged",
                "trace": list(self.trace)}

    @property
    def remaining_monotone(self):
        """规划第 6 节原义：逐段剩余偏差单调不增，允许 1 次反弹。

        注意：累计长度单调递增，remaining=target-total 恒单调递减，
        正常路径下该指标恒成立——判别力弱，保留仅为兑现规划口径，
        不能单独作为收敛证据。真正防震荡用 budget_stable。
        """
        rems = [abs(r["remaining"]) for r in self.trace]
        rebounds = sum(1 for a, b in zip(rems, rems[1:]) if b > a)
        return rebounds <= 1

    @property
    def budget_stable(self):
        """预算修正是否稳定：相邻预算反向变动且幅度 >20% 记一次震荡。

        与 remaining_monotone 是两个不同判据，不得共用名称（契约破裂防线）。
        """

        budgets = [r["budget"] for r in self.trace
                   if r.get("budget") is not None]
        swings = 0
        for a, b, c in zip(budgets, budgets[1:], budgets[2:]):
            if a == 0 or b == 0:
                continue
            d1, d2 = (b - a) / float(a), (c - b) / float(b)
            if d1 * d2 < 0 and abs(d1) > 0.2 and abs(d2) > 0.2:
                swings += 1
        return swings == 0


def plan(target, params=None):
    """返回只读的计划快照，不执行生成。"""
    c = LengthController(target, params)
    return {"target": target, "lo": c.lo, "hi": c.hi,
            "hard_max": c.hard_max, "segments": c.segments,
            "initial_budget": c.initial_budget,
            "count_mode": c.params["count_mode"]}
