# -*- coding: utf-8 -*-
"""临时脚本：两段请求取指定 run 的 job 日志（先取 302 Location，再裸下载）。用完即删。"""
import json
import sys
import urllib.request

REPO = "wu5313/engine-iter-qa"
RUN = sys.argv[1] if len(sys.argv) > 1 else "47502624398"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


opener_noredir = urllib.request.build_opener(NoRedirect)


def api(url):
    req = urllib.request.Request(url, headers={"User-Agent": "wb-ci-check",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=40) as r:
        return json.loads(r.read().decode("utf-8"))


jobs = api("https://api.github.com/repos/%s/actions/runs/%s/jobs" % (REPO, RUN))
for j in jobs.get("jobs", []):
    print("=" * 70)
    print("JOB: %s  conclusion=%s  id=%s" % (j["name"], j["conclusion"], j["id"]))
    if j["conclusion"] == "success":
        continue
    url = "https://api.github.com/repos/%s/actions/jobs/%s/logs" % (REPO, j["id"])
    req = urllib.request.Request(url, headers={"User-Agent": "wb-ci-check",
                                               "Accept": "application/vnd.github+json"})
    try:
        opener_noredir.open(req, timeout=40)
        print("(未拿到重定向)")
        continue
    except urllib.error.HTTPError as e:
        loc = e.headers.get("Location")
    if not loc:
        print("(无 Location)")
        continue
    data = urllib.request.urlopen(urllib.request.Request(loc), timeout=120).read()
    text = data.decode("utf-8", "replace")
    lines = text.splitlines()
    # 截取失败相关片段
    keep = []
    for i, ln in enumerate(lines):
        if any(k in ln for k in ("FAILED", "Error", "error:", "AssertionError",
                                 "short test summary", "passed", "failed", "Traceback",
                                 "_ test_", "E   ")):
            keep.append(ln[:300])
    print("\n".join(keep[-70:]))
