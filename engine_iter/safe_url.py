# -*- coding: utf-8 -*-
"""safe_url.py — C103-ITER 零依赖安全 URL 访问工具（P1-6）。

设计边界：
  1. 生产运行时只用标准库（urllib.parse / urllib.request），不引入 pip 包；
  2. 默认仅允许 http / https；file://、data:、javascript: 等硬拒绝；
  3. 可选 host 白名单（精确匹配），禁止 URL 内嵌凭据；
  4. 重定向同样经过校验，防止白名单被二次跳转绕过；
  5. 不调用外部模型 API、不训练、不改门禁/账单。

接入范围：token_length_guide.py 的 _post_json。c072—c094 等实验脚本的
criteria_hash / 脚本 SHA256 已在 FROZEN.md 冻结，批量替换会破坏冻结链，
故本模块只提供能力，由主理人裁决是否迁移实验资产。
"""
from __future__ import unicode_literals

import urllib.parse
import urllib.request

DEFAULT_ALLOWED_SCHEMES = ("http", "https")
DEFAULT_TIMEOUT = 30
ALWAYS_DENIED_SCHEMES = frozenset(("file", "data", "javascript"))


class UnsafeURLError(ValueError):
    """scheme / host 不在白名单，或 URL 形态不安全时抛出的明确异常。"""


def _parse_url(url):
    if isinstance(url, urllib.request.Request):
        raw = url.full_url
    elif isinstance(url, bytes):
        raw = url.decode("utf-8", "replace")
    elif isinstance(url, str):
        raw = url
    else:
        raise UnsafeURLError("URL 必须是字符串或 urllib.request.Request，实际 %s"
                             % type(url).__name__)
    parsed = urllib.parse.urlsplit(raw)
    return raw, parsed


def validate_url(url, allowed_schemes=DEFAULT_ALLOWED_SCHEMES, allowed_hosts=None):
    """校验 URL 并返回原始字符串；不安全即抛 UnsafeURLError（fail-closed）。"""
    raw, parsed = _parse_url(url)
    scheme = (parsed.scheme or "").lower()
    if scheme in ALWAYS_DENIED_SCHEMES:
        raise UnsafeURLError("禁止的 URL scheme：%s（拒绝 file:// 与内嵌资源）" % scheme)
    allowed = tuple(str(s).lower() for s in (allowed_schemes or ()))
    if scheme not in allowed:
        raise UnsafeURLError("URL scheme 不在白名单：%r（允许：%s）"
                             % (scheme, ", ".join(allowed) or "空"))
    if parsed.username or parsed.password:
        raise UnsafeURLError("URL 禁止内嵌用户名/密码凭据")
    host = (parsed.hostname or "").lower()
    if not host:
        raise UnsafeURLError("URL 缺少主机名：%s" % raw)
    if allowed_hosts is not None:
        hosts = tuple(str(h).lower() for h in allowed_hosts)
        if host not in hosts:
            raise UnsafeURLError("URL host 不在白名单：%s（允许：%s）"
                                 % (host, ", ".join(hosts) or "空"))
    return raw


class _GuardedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """对跳转目标复用同一套 scheme / host 校验，防止白名单旁路。"""

    def __init__(self, allowed_schemes, allowed_hosts):
        self._allowed_schemes = tuple(allowed_schemes)
        self._allowed_hosts = allowed_hosts

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_url(newurl, self._allowed_schemes, self._allowed_hosts)
        return super(_GuardedRedirectHandler, self).redirect_request(
            req, fp, code, msg, headers, newurl)


def safe_urlopen(url, allowed_schemes=DEFAULT_ALLOWED_SCHEMES,
                 timeout=DEFAULT_TIMEOUT, allowed_hosts=None):
    """校验后打开 URL，返回与 urllib.request.urlopen 一致的响应对象。

    :param url: 字符串或 urllib.request.Request
    :param allowed_schemes: 允许的 scheme 元组，默认 ('http', 'https')
    :param timeout: 超时秒数
    :param allowed_hosts: 可选 host 精确白名单；None 表示不限制 host
    """
    validate_url(url, allowed_schemes, allowed_hosts)
    opener = urllib.request.build_opener(
        _GuardedRedirectHandler(tuple(allowed_schemes), allowed_hosts))
    return opener.open(url, timeout=timeout)
