# -*- coding: utf-8 -*-
"""trivy Windows 包：16 线程分片 + 断点续传 + 低速自动换源 + sha256 校验。"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

VER = "0.76.2"
BASE = r"D:\Workbuddy\写作库\.workbuddy\qa\_trivy"
MIRRORS = [
    "https://ghproxy.net/https://github.com/aquasecurity/trivy/releases/download/",
    "https://gh-proxy.com/https://github.com/aquasecurity/trivy/releases/download/",
    "https://github.com/aquasecurity/trivy/releases/download/",
]
ZIP_NAME = "trivy_%s_windows-64bit.zip" % VER
SUMS_NAME = "trivy_%s_checksums.txt" % VER
OUT = os.path.join(BASE, ZIP_NAME)
RUNTIME = os.path.join(BASE, "runtime")
PARTS = 16
RETRIES = 10
LOW_SPEED_KB = 60
CHUNK = 256 * 1024


def asset_url(mirror, name):
    return mirror + "v%s/%s" % (VER, name)


def _curl_head(url):
    cp = subprocess.run(["curl", "-sI", "-L", "--max-time", "40", url],
                        capture_output=True, text=True)
    if cp.returncode != 0:
        return None
    heads = cp.stdout.lower()
    m = re.findall(r"content-length:\s*(\d+)", heads)
    if not m or "accept-ranges: bytes" not in heads:
        return None
    return int(m[-1])


def head_size():
    for mirror in MIRRORS:
        size = _curl_head(asset_url(mirror, ZIP_NAME))
        if size:
            print("可用镜像：%s" % mirror.split("/")[2], flush=True)
            return size, mirror
    raise RuntimeError("所有镜像均不支持 Range 或不可达")


def expected_sha256():
    for mirror in MIRRORS:
        try:
            cp = subprocess.run(["curl", "-sL", "--max-time", "40",
                                 asset_url(mirror, SUMS_NAME)],
                                capture_output=True, text=True)
            if cp.returncode != 0:
                continue
            for line in cp.stdout.splitlines():
                parts = line.split()
                if len(parts) == 2 and parts[1].strip() == ZIP_NAME:
                    return parts[0].strip()
        except OSError:
            continue
    raise RuntimeError("checksums.txt 获取失败")


def _mirror_for(state):
    with state["lock"]:
        idx = state["mirror_seq"] % len(MIRRORS)
    return MIRRORS[idx], idx


def fetch(part, start, end, state):
    dest = OUT + ".part%d" % part
    expect = end - start + 1
    have = os.path.getsize(dest) if os.path.exists(dest) else 0
    if have > expect:                 # 异常大分片作废重下
        with open(dest, "wb"):
            pass
        have = 0
    if have == expect:
        return

    for attempt in range(RETRIES):
        with state["lock"]:
            if state["switch_flag"]:
                state["switch_flag"] = False
                state["mirror_seq"] += 1
            if attempt:
                state["mirror_seq"] += 1
        mirror, idx = _mirror_for(state)
        resume = start + have
        try:
            req = urllib.request.Request(asset_url(mirror, ZIP_NAME),
                                         headers={"Range": "bytes=%d-%d" % (resume, end)})
            with urllib.request.urlopen(req, timeout=180) as r, open(dest, "ab") as f:
                while True:
                    chunk = r.read(CHUNK)
                    if not chunk:
                        break
                    f.write(chunk)
                    have += len(chunk)
                    with state["lock"]:
                        state["done"] += len(chunk)
            if have == expect:
                return
            raise RuntimeError("分片 %d 字节数 %d != %d" % (part, have, expect))
        except Exception as ex:                      # noqa: BLE001 - 换源续传
            state["errors"][part] = "%s -> %s" % (idx, repr(ex))
            have = os.path.getsize(dest) if os.path.exists(dest) else 0
    raise RuntimeError("分片 %d 下载失败：%s" % (part, state["errors"][part]))


def main():
    os.makedirs(BASE, exist_ok=True)
    size, first_mirror = head_size()
    want = expected_sha256()
    step = (size + PARTS - 1) // PARTS
    print("总大小 %.2f MB，%d 分片，sha256=%s" % (size / 1048576.0, PARTS, want), flush=True)

    ranges = []
    done_initial = 0
    for i in range(PARTS):
        start = i * step
        end = min(size - 1, start + step - 1)
        if start > end:
            continue
        dest = OUT + ".part%d" % i
        have = os.path.getsize(dest) if os.path.exists(dest) else 0
        have = min(have, end - start + 1)
        done_initial += have
        ranges.append((i, start, end))

    state = {"done": done_initial, "lock": threading.Lock(), "errors": {},
             "mirror_seq": MIRRORS.index(first_mirror), "switch_flag": False}
    threads = []
    for i, start, end in ranges:
        t = threading.Thread(target=fetch, args=(i, start, end, state), daemon=True)
        t.start()
        threads.append(t)

    t0, last, slow_samples = time.time(), done_initial, 0
    while any(t.is_alive() for t in threads):
        time.sleep(1)
        done = state["done"]
        speed = (done - last) / 1024.0
        last = done
        print("下载 %.1f%% ｜ %.0f KB/s" % (100.0 * done / size, speed), flush=True)
        if speed < LOW_SPEED_KB:
            slow_samples += 1
            if slow_samples >= 5:
                with state["lock"]:
                    state["switch_flag"] = True   # 只在下一次连接生效，不打断当前流
                print("低速连续 5 秒，下一次连接换源", flush=True)
                slow_samples = 0
        else:
            slow_samples = 0
    for t in threads:
        t.join()
    if state["done"] != size:
        raise RuntimeError("下载字节数不符：%d != %d" % (state["done"], size))

    with open(OUT, "wb") as out:
        for i, _, _ in ranges:
            with open(OUT + ".part%d" % i, "rb") as f:
                out.write(f.read())
    if os.path.getsize(OUT) != size:
        raise RuntimeError("合并后大小不符")

    h = hashlib.sha256()
    with open(OUT, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    got = h.hexdigest()
    if got != want:
        raise RuntimeError("sha256 不符：%s != %s" % (got, want))
    print("sha256 校验通过", flush=True)

    shutil.rmtree(RUNTIME, ignore_errors=True)
    with zipfile.ZipFile(OUT) as z:
        z.extractall(RUNTIME)
    for i, _, _ in ranges:
        os.remove(OUT + ".part%d" % i)
    print("解压完成：%s" % RUNTIME, flush=True)
    print("耗时 %.1fs" % (time.time() - t0), flush=True)


if __name__ == "__main__":
    sys.exit(main())
