# -*- coding: utf-8 -*-
r"""route_exec_closure.py — 路由激活→专家执行闭环差集（C098 ④，零依赖）

MoE 第一性：gate.py 明确「路由说激活、调度没执行」是静默失效。本模块把这条
原则变成可审计断言：对比 plan.experts.active（声明激活）与实际执行清单，
差集非空即不 ok，由调用方据此产 critical finding / 独立工件。

硬边界：
  * 只读比对，不执行专家、不改 findings、不改门禁；
  * 无法判定（入参非法）时 fail-closed 返回 ok=False，绝不静默判通过；
  * 差集按声明顺序去重，便于稳定审计。
  * C101-ITER / P0-1：执行失败回执并入 missing；空激活集 ok=False。
"""
from __future__ import unicode_literals


def _dedup(seq):
    out = []
    for x in seq or []:
        x = str(x)
        if x not in out:
            out.append(x)
    return out


def compare(planned, executed, failed=None):
    """对比声明激活清单、成功执行回执与执行失败回执。

    返回 {ok, planned, executed, failed, missing, unexpected, reason}。
    missing   = 声明激活但未成功执行（含 run() 抛异常，静默失效，重点）
    unexpected= 未声明却执行/尝试执行（越权激活）
    failed    = 有独立失败回执的专家（C101-ITER 新增，调用方从异常分支填充）

    C101-ITER / P0-1：成功回执只由 e.run() 正常返回后写入；异常专家即使曾
    被调度也不算 executed。空激活集同样不可信——「什么都没激活」不能证明闭环。
    """
    if not isinstance(planned, (list, tuple)) or not isinstance(executed, (list, tuple)):
        return {"ok": False, "planned": [], "executed": [], "failed": [],
                "missing": [], "unexpected": [],
                "reason": "fail_closed: planned/executed 必须是列表"}
    p, e = _dedup(planned), _dedup(executed)
    f = _dedup(failed)
    ps, es, fs = set(p), set(e), set(f)
    # 失败回执并入 missing：声明激活但 run() 抛异常 = 未成功执行
    missing = [x for x in p if x not in es or x in fs]
    unexpected = [x for x in e if x not in ps]
    unexpected += [x for x in f if x not in ps and x not in unexpected]
    if not p:
        ok = False
        reason = "无任何专家激活，闭环不可信"
    else:
        ok = not missing and not unexpected
        reason = ("闭环一致：%d 个声明专家全部执行" % len(p)) if ok else (
            "差集非空：未执行=%s；越权执行=%s；执行异常=%s"
            % (missing, unexpected, [x for x in f if x in ps]))
    return {"ok": ok, "planned": p, "executed": e, "failed": f,
            "missing": missing, "unexpected": unexpected, "reason": reason}
