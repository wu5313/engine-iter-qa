# -*- coding: utf-8 -*-
"""path_resolver.py — C103-ITER 零依赖可移植路径解析工具（P1-7）。

用途：criteria JSON 中历史硬编码盘符路径属于冻结实验资产，不能原地改写
（会破坏 criteria_hash / 脚本 SHA256）。本模块提供非破坏能力：
  * ${ENGINE_ROOT}  —— 当前 engine_iter 目录；
  * ${USER_HOME}    —— 当前用户 home；
  * 相对路径        —— 相对 base_dir（默认 ENGINE_ROOT）解析；
  * 绝对路径        —— 原样规范化，不做猜测性改写。

接入说明：c087_xuanhuan_corpus.py 的脚本 SHA256 已在 FROZEN.md 记录，
故本次不改该脚本，只提供 resolve_path() 与 qa_path_resolver.py 证据；
是否切换到占位符判据由主理人裁决。
"""
from __future__ import unicode_literals

import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_DRIVE_RE = re.compile(r"(?:^|[\s'\"])([A-Za-z]):[\\/]")


class PathResolveError(ValueError):
    """未知占位符 / 路径不存在（must_exist）时抛出。"""


def has_drive_letter(text):
    """检测文本中是否出现 Windows 盘符绝对路径（用于冻结回归检查）。"""
    return bool(_DRIVE_RE.search(text or ""))


def resolve_path(value, engine_root=None, user_home=None, base_dir=None,
                 must_exist=False):
    """解析 ${ENGINE_ROOT}/${USER_HOME} 与相对路径，返回规范化本地路径。

    :param value: 含占位符的字符串，或相对/绝对路径
    :param engine_root: 覆盖 ENGINE_ROOT，默认本模块所在目录
    :param user_home: 覆盖 USER_HOME，默认 os.path.expanduser('~')
    :param base_dir: 相对路径基准，默认 engine_root
    :param must_exist: True 时要求解析结果存在，否则抛 PathResolveError
    """
    if not isinstance(value, str):
        raise PathResolveError("路径必须是字符串，实际 %s" % type(value).__name__)
    roots = {
        "ENGINE_ROOT": os.path.abspath(engine_root or HERE),
        "USER_HOME": os.path.abspath(user_home or os.path.expanduser("~")),
    }

    def _replace(match):
        key = match.group(1)
        if key not in roots:
            raise PathResolveError("未知路径占位符：${%s}" % key)
        return roots[key]

    resolved = PLACEHOLDER_RE.sub(_replace, value)
    if os.path.isabs(resolved):
        path = os.path.normpath(resolved)
    else:
        path = os.path.normpath(os.path.join(base_dir or roots["ENGINE_ROOT"],
                                             resolved))
    if must_exist and not os.path.exists(path):
        raise PathResolveError("解析后的路径不存在：%s" % path)
    return path


def resolve_in_obj(obj, engine_root=None, user_home=None, base_dir=None):
    """递归解析 dict/list/tuple 中的字符串值；键名保持不变。"""
    if isinstance(obj, str):
        return resolve_path(obj, engine_root=engine_root, user_home=user_home,
                            base_dir=base_dir)
    if isinstance(obj, dict):
        return {k: resolve_in_obj(v, engine_root=engine_root, user_home=user_home,
                                  base_dir=base_dir) for k, v in obj.items()}
    if isinstance(obj, list):
        return [resolve_in_obj(v, engine_root=engine_root, user_home=user_home,
                               base_dir=base_dir) for v in obj]
    if isinstance(obj, tuple):
        return tuple(resolve_in_obj(v, engine_root=engine_root,
                                    user_home=user_home, base_dir=base_dir)
                     for v in obj)
    return obj
