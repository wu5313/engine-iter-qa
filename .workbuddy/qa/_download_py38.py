# -*- coding: utf-8 -*-
"""16 线程分片下载 Python 3.8 embeddable 包并测速（低速即换源）。"""
import os
import sys
import threading
import time
import urllib.request
import zipfile

URL = "https://www.python.org/ftp/python/3.8.10/python-3.8.10-embed-amd64.zip"
BASE = r"D:\Workbuddy\写作库\.workbuddy\qa\_python38"
OUT = os.path.join(BASE, "python-3.8.10-embed-amd64.zip")
RUNTIME = os.path.join(BASE, "runtime")
PARTS = 16
RETRIES = 3
LOW_SPEED_KB = 100


def head():
    req = urllib.request.Request(URL, method="HEAD")
    with urllib.request.urlopen(req, timeout=30) as r:
        size = int(r.headers["Content-Length"])
        if r.headers.get("Accept-Ranges", "").lower() != "bytes":
            raise RuntimeError("资源不支持 Range，无法多线程聚合")
    return size


def fetch(part, start, end, state):
    dest = OUT + ".part%d" % part
    for attempt in range(RETRIES):
        try:
            req = urllib.request.Request(URL, headers={"Range": "bytes=%d-%d" % (start, end)})
            with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
                while True:
                    chunk = r.read(64 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)
                    with state["lock"]:
                        state["done"] += len(chunk)
            state["errors"][part] = None
            return
        except Exception as ex:                      # noqa: BLE001 - 下载失败需重试
            state["errors"][part] = repr(ex)
    raise RuntimeError("分片 %d 下载失败：%s" % (part, state["errors"][part]))


def main():
    os.makedirs(BASE, exist_ok=True)
    size = head()
    print("总大小 %.2f MB，%d 分片" % (size / 1024.0 / 1024, PARTS), flush=True)
    step = (size + PARTS - 1) // PARTS
    state = {"done": 0, "lock": threading.Lock(), "errors": {}}
    threads = []
    for i in range(PARTS):
        start = i * step
        end = min(size - 1, start + step - 1)
        if start > end:
            continue
        t = threading.Thread(target=fetch, args=(i, start, end, state), daemon=True)
        t.start()
        threads.append(t)

    t0 = time.time()
    last = 0
    while any(t.is_alive() for t in threads):
        time.sleep(1)
        done = state["done"]
        speed = (done - last) / 1024.0
        last = done
        print("下载 %.1f%% ｜ %.0f KB/s" % (100.0 * done / size, speed), flush=True)
        if time.time() - t0 > 10 and speed < LOW_SPEED_KB:
            print("低速（<100KB/s），建议换源", flush=True)

    for t in threads:
        t.join()
    if state["done"] != size:
        raise RuntimeError("下载字节数不符：%d != %d" % (state["done"], size))

    with open(OUT, "wb") as out:
        for i in range(PARTS):
            part = OUT + ".part%d" % i
            if not os.path.exists(part):
                continue
            with open(part, "rb") as f:
                out.write(f.read())
            os.remove(part)
    if os.path.getsize(OUT) != size:
        raise RuntimeError("合并后大小不符")

    shutil_rmtree = __import__("shutil").rmtree
    shutil_rmtree(RUNTIME, ignore_errors=True)
    with zipfile.ZipFile(OUT) as z:
        z.extractall(RUNTIME)
    print("解压完成：%s" % RUNTIME, flush=True)
    print("耗时 %.1fs" % (time.time() - t0), flush=True)


if __name__ == "__main__":
    sys.exit(main())
