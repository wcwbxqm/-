"""下载并校验 RapidLaTeXOCR 权重。--vectors 仅用于重建随源码交付的词向量。"""

import argparse
import hashlib
import json
import os
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = {
    "decoder.onnx": "bd695497bf1b22279b7626f5916c79226e1e244c84355f8da7edfd2d921d0072",
    "encoder.onnx": "01bf5dc25539ca0cd5b1bd29296ea495977a6ba5f629dc4178277809d26e5e7d",
    "image_resizer.onnx": "e0b075c39700f64d50400f39c8fc186bbb3b5d84d31864008313f376603aca9d",
    "tokenizer.json": "1dc27b18d6a518d0d5ff3f4bb7bd98521fe80ad39e5b2a246d4109f1bb9d5019",
}
ZH = "bcf300540fbd15b1b0aac358f327f2a31de8992b346162d5600f843514da0e98"


def fetch(url, path, digest, source=None):
    def check(f):
        with f.open("rb") as fp:
            return hashlib.file_digest(fp, "sha256").hexdigest() == digest

    path.parent.mkdir(exist_ok=True, parents=True)
    if path.exists() and check(path):
        return
    part = path.with_suffix(".part")
    try:
        with (
            open(source, "rb") if source else urllib.request.urlopen(url, timeout=60) as src,
            part.open("wb") as dest,
        ):
            shutil.copyfileobj(src, dest)
        if not check(part):
            raise ValueError("文件摘要不匹配，未安装 " + path.name)
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


def extract(wheel):
    import io

    import msgpack
    import numpy as np
    from spacy.strings import hash_string

    with zipfile.ZipFile(wheel) as z:
        root = "zh_core_web_md/zh_core_web_md-3.8.0/"
        data = ROOT / "cuoti" / "resources"
        data.mkdir(exist_ok=True)
        (data / "LICENSE.zh_vectors").write_bytes(z.read(root + "LICENSE"))
        vocab = msgpack.unpackb(z.read(root + "vocab/key2row"), strict_map_key=False)
        vec = np.load(io.BytesIO(z.read(root + "vocab/vectors")), allow_pickle=False)
        lookup = {}
        for s in json.loads(z.read(root + "vocab/strings.json")):
            if 1 <= len(s) <= 8 and s.isalnum() and "\u4e00" <= s[0] <= "\u9fff":
                i = vocab.get(hash_string(s))
                if i is not None:
                    lookup[s] = i
        # 每行单独量化，解码后按行归一化，余弦不受缩放因子影响。
        quant = np.rint(vec * 127 / np.maximum(abs(vec).max(axis=1, keepdims=True), 1e-6)).astype("int8")
        np.savez_compressed(
            data / "zh_vectors.npz",
            vectors=quant,
            terms=np.array(json.dumps(lookup, ensure_ascii=False, separators=(",", ":")).encode()),
        )
        print(len(lookup), "中文词条", vec.shape)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--vectors", action="store_true")
    p.add_argument("--source", type=Path, help="从本地目录获取已下载的文件")
    args = p.parse_args()
    if args.vectors:
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "zh.whl"
            fetch(
                "https://github.com/explosion/spacy-models/releases/download/zh_core_web_md-3.8.0/zh_core_web_md-3.8.0-py3-none-any.whl",
                path,
                ZH,
                args.source / "zh.whl" if args.source else None,
            )
            extract(path)
    else:
        for file, digest in WEIGHTS.items():
            fetch(
                "https://github.com/RapidAI/RapidLaTeXOCR/releases/download/v0.0.0/" + file,
                ROOT / "models" / "latex" / file,
                digest,
                args.source / file if args.source else None,
            )
            print(file, "校验通过")
