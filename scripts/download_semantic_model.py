# -*- coding: utf-8 -*-
"""下载并保存本地语义检索模型（BAAI/bge-small-zh-v1.5）。

模型约 92 MB，不随仓库提交；运行后 data/models/ 下会出现本地权重。
首次使用需要安装 requirements-semantic.txt。
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "models" / "bge-small-zh-v1.5"


def main() -> None:
    from transformers import AutoModel, AutoTokenizer

    model_name = "BAAI/bge-small-zh-v1.5"
    print("下载 tokenizer:", model_name)
    tokenizer = AutoTokenizer.from_pretrained(model_name)
    print("下载模型:", model_name)
    model = AutoModel.from_pretrained(model_name, trust_remote_code=False, use_safetensors=True)
    OUT.mkdir(parents=True, exist_ok=True)
    tokenizer.save_pretrained(str(OUT))
    model.save_pretrained(str(OUT), safe_serialization=True)
    print("已保存到:", OUT)


if __name__ == "__main__":
    main()
