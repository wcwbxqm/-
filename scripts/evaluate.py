"""外部学科标签诊断与两阶段标注集评估。输入题干不写入数据库或报告。"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import sys
import tempfile
import urllib.request
from collections import Counter
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
REV = "d6e7b716d8ac694f38969a6c0407437d1fded799"
CS_SUBJECTS = {"数据结构", "计算机组成原理", "操作系统", "计算机网络"}
COURSES = {
    "computer_science": ("计算机408（四门）", "5a0ba2cf68147a330ac37a34cf4c68bd4590d9f5dd7e5ea5eee7b49fbe9ded6b"),
    "college_mathematics": ("数学", "480e71728c8d5e70cecfab238ae1e5c31e425d0d9d109ee6822ea6c563d3ddea"),
    "high_school_mathematics": ("数学", "8fa2fd48768defe7473e1b13f3d3864f792ae99a153f1eb6fea8b4d2842f021d"),
    "high_school_physics": ("物理", "c21a1c6725d2933f0ebd52e1b300a9bb7d49e37097fbe58ad8c256da82bf5b91"),
}


def external(conn, idx, folder):
    from cuoti.core.quality import canonical

    known = {canonical(r[0]) for r in conn.execute("SELECT stem FROM questions")}
    counts = {}
    for course, (gold, sha) in COURSES.items():
        if folder:
            data = (folder / (course + ".csv")).read_bytes()
        else:
            url = f"https://raw.githubusercontent.com/haonan-li/CMMLU/{REV}/data/test/{course}.csv"
            with urllib.request.urlopen(url, timeout=30) as resp:
                data = resp.read(1000000)
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError("CMMLU 摘要校验失败 " + course)
        out = Counter()
        skip = 0
        for row in csv.DictReader(io.StringIO(data.decode("utf-8-sig"))):
            query = row["Question"].strip()
            if not query or canonical(query) in known:
                skip += 1
                continue
            known.add(canonical(query))
            # 特意隐藏学科，比较四门计算机课程与数学/物理首条命中的排序分。应用实际输入要求选科。
            hits = idx.search_kps(query, 5)
            if not hits:
                pred = "无匹配"
            elif (
                len(hits) > 1
                and hits[0]["score"] == hits[1]["score"]
                and hits[0]["subject"] != hits[1]["subject"]
            ):
                pred = "并列"
            else:
                pred = hits[0]["subject"]
            out[pred] += 1
        correct = (
            sum(out[s] for s in CS_SUBJECTS)
            if course == "computer_science"
            else out[gold]
        )
        counts[course] = {
            "label": gold,
            "skipped": skip,
            "n": sum(out.values()),
            "correct": correct,
            "predictions": dict(out),
        }
    return {
        "backend": idx.vector_backend,
        "source": "CMMLU test / " + REV,
        "task": "仅凭题干推测宽学科。并列算未命中。无知识点、根因或学习成效标签。",
        "courses": counts,
    }


def labeled(conn, idx, kg, rows):
    from cuoti.core.quality import canonical
    from cuoti.core.trace import infer

    counts = Counter(dict(n=0, retrieved_first=0, retrieved_top3=0, root_given_topic=0, root_end_to_end=0))
    seen = set()
    for row in rows:
        text, sub, kp, root, m = (row[k] for k in ("text", "subject", "kp", "root", "mastery"))
        key = (sub, canonical(text))
        if (
            not key[1]
            or key in seen
            or not m
            or kp not in m
            or root not in m
            or any(not kg.has(k) or kg.node(k)["subject"] != sub or not 0 <= v <= 1 for k, v in m.items())
        ):
            raise ValueError("重复题干或缺少同科掌握度标注")
        seen.add(key)
        hits = [r["id"] for r in idx.search_kps(text, 3, subject=sub)]

        def diagnose(kid):
            # 未标注的基础知识使用中性先验，不读取演示掌握度和历史错误。
            prior = {k: m.get(k, 0.5) for k in kg.nodes}
            return infer(
                conn, kg, [kid], error_type=row.get("error_type", "程序性错误"), mastery_override=prior
            )["root_cause"]

        counts["n"] += 1
        counts["retrieved_first"] += hits[:1] == [kp]
        counts["retrieved_top3"] += kp in hits
        counts["root_given_topic"] += diagnose(kp) == root
        counts["root_end_to_end"] += bool(hits) and diagnose(hits[0]) == root
    if not counts["n"]:
        raise ValueError("标注集为空")
    return {"task": "本地标注集，统计命中数，不推断学习成效", "counts": dict(counts)}


def main():
    os.environ["EMBED_BACKEND"] = "fasttext"
    from cuoti.core import db
    from cuoti.core.kg import KnowledgeGraph
    from cuoti.core.retrieve import HybridIndex

    parser = argparse.ArgumentParser()
    parser.add_argument("--labels", type=Path, help="脱敏、按题去重的 JSONL 标注集")
    parser.add_argument("--cmmlu", type=Path, help="CMMLU data/test 路径，缺省下载指定版本")
    args = parser.parse_args()
    os.environ["CUOTI_SEED_HISTORY"] = "0"
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "evaluation.db"
        db.init_db(path)
        with closing(db.get_conn(path)) as conn:
            kg = KnowledgeGraph.load(conn)
            idx = HybridIndex(conn, kg)
            if args.labels:
                with args.labels.open(encoding="utf-8-sig") as src:
                    result = labeled(conn, idx, kg, (json.loads(line) for line in src if line.strip()))
            else:
                result = external(conn, idx, args.cmmlu)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
