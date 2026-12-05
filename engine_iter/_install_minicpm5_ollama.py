"""Install MiniCPM5-1B into local Ollama store from the already-verified GGUF.

Zero third-party dependencies. Reuses the local GGUF (SHA256 identical to the
official Ollama model layer) via hard link; fetches only the official small
layers and manifest. No 688MB re-download.
"""
import json
import os
import urllib.request
import safe_url

BASE = r"D:\MoE-AI\_models\ollama"
BLOBS = os.path.join(BASE, "blobs")
MANIFESTS = os.path.join(BASE, "manifests")
SRC = r"D:\MoE-AI\engine_iter\_c071_runtime\models\MiniCPM5-1B-Q4_K_M.gguf"
MODEL_DIGEST = "81b64d05a23b17b34c475f42b3e72fbde62d4b92cc34541f7a8031d0752deafa"
DST = os.path.join(BLOBS, "sha256-" + MODEL_DIGEST)
MANIFEST_URL = "https://registry.ollama.ai/v2/openbmb/minicpm5/manifests/latest"


def main():
    assert os.path.isfile(SRC), "source GGUF missing: " + SRC
    assert os.path.getsize(SRC) == 688065920, "source GGUF size mismatch"

    if not os.path.exists(DST):
        os.link(SRC, DST)
    assert os.path.samefile(SRC, DST), "hard link verification failed"
    print("MODEL_BLOB_OK path=%s size=%d" % (DST, os.path.getsize(DST)))

    req = urllib.request.Request(
        MANIFEST_URL,
        headers={"Accept": "application/vnd.docker.distribution.manifest.v2+json"},
    )
    with safe_url.safe_urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8")
    manifest = json.loads(raw)

    model_layer = [x for x in manifest["layers"]
                   if x["mediaType"] == "application/vnd.ollama.image.model"]
    assert len(model_layer) == 1, "unexpected manifest model layers"
    assert model_layer[0]["digest"] == "sha256:" + MODEL_DIGEST, \
        "manifest model digest mismatch"
    assert model_layer[0]["size"] == 688065920, "manifest model size mismatch"

    mdir = os.path.join(MANIFESTS, "registry.ollama.ai", "openbmb", "minicpm5")
    os.makedirs(mdir, exist_ok=True)
    mpath = os.path.join(mdir, "latest")
    with open(mpath, "w", encoding="utf-8", newline="\n") as f:
        f.write(raw)
    print("MANIFEST_OK path=%s layers=%d" % (mpath, len(manifest["layers"])))

    all_refs = list(manifest["layers"]) + [manifest["config"]]
    for ref in all_refs:
        digest = ref["digest"].split(":", 1)[1]
        p = os.path.join(BLOBS, "sha256-" + digest)
        exists = os.path.isfile(p)
        size_ok = exists and os.path.getsize(p) == ref["size"]
        print("LAYER %s expected=%d exists=%s size_ok=%s" %
              (digest[:16], ref["size"], exists, size_ok))
        assert size_ok, "layer missing or size mismatch: " + digest


if __name__ == "__main__":
    main()
