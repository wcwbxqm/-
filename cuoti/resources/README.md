中文静态词向量来自 [Explosion zh_core_web_md 3.8.0](https://github.com/explosion/spacy-models/releases/tag/zh_core_web_md-3.8.0) 中的 fastText CBOW 向量（OSCAR Common Crawl + Wikipedia，向量许可 CC0，模型 MIT，见 LICENSE.zh_vectors）。保留中文词表和按行 int8 量化的 300 维向量。未包含其他流水线模型。
开发者重建时另装 spacy 3.8 与 msgpack，运行 python scripts/prepare_models.py --vectors。
