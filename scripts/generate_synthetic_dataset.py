# -*- coding: utf-8 -*-
"""生成大规模“合成”评测数据（不是真实学生数据）。

输出到 data/synthetic/：
- trace_cases.jsonl      20,000 个带根因标签的合成溯源案例
- students.jsonl         1,000 个合成学生状态
- review_events.jsonl    约 10 万条合成复习事件
- retrieval_queries.jsonl 1,500 条合成查询
- meta.json

用途：压力测试、排期/校准实验、界面长期使用模拟。
注意：这些记录是程序生成的，不能当作真实学习效果。
"""
from __future__ import annotations

import json
import math
import random
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cuoti.core.db import get_conn, init_db, interval_for
from cuoti.core.kg import KnowledgeGraph
from cuoti.core.scheduler import bkt_update, fsrs_retrievability, fsrs_update

OUT = ROOT / "data" / "synthetic"
ERROR_TYPES = ["概念性错误", "程序性错误", "计算性错误", "审题错误", "策略性错误"]
SEED = 20261219
rng = random.Random(SEED)

init_db()
conn = get_conn()
kg = KnowledgeGraph.load(conn)
OUT.mkdir(parents=True, exist_ok=True)


def dump_jsonl(path: Path, rows):
    with path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


# 1) 带标签的合成溯源案例
eligible = []
for kp in kg.nodes:
    anc = kg.ancestor_paths(kp, max_depth=4)
    deep = [a for a, info in anc.items() if info["depth"] >= 2]
    if deep:
        eligible.append((kp, deep, anc))

trace_rows = []
for i in range(20000):
    target, deep, anc = rng.choice(eligible)
    defects = {a: rng.uniform(0.05, 0.45) for a in anc}
    true_root = rng.choice(deep)
    defects[true_root] = rng.uniform(0.80, 0.95)
    for a in anc:
        if a != true_root and rng.random() < 0.2:
            defects[a] = rng.uniform(0.55, 0.78)
    override = {nid: round(1.0 - rng.uniform(0.05, 0.20), 3) for nid in kg.nodes}
    for a, d in defects.items():
        override[a] = round(max(0.05, min(0.95, 1.0 - d)), 3)
    target_mastery = round(rng.uniform(0.58, 0.72), 3)
    override[target] = target_mastery
    # 标签必须与评分模型的定义一致：取“缺陷 × 路径强度 × 层级衰减”的最大者，
    # 否则 20k 样本的标签会与评分目标错位，指标没有可比性。
    gt_scores = {
        a: (defects[a] ** 0.8) * (anc[a]["weight"] ** 0.8) * (0.9 ** anc[a]["depth"])
        for a in anc
    }
    gt_scores[target] = (1.0 - target_mastery) ** 0.8
    label_root = max(gt_scores, key=lambda k: gt_scores[k]) if gt_scores else target
    trace_rows.append({
        "id": f"syn-trace-{i + 1:05d}",
        "target_kp": target,
        "target_name": kg.name(target),
        "true_root": label_root,
        "true_root_name": kg.name(label_root),
        "error_type": rng.choice(ERROR_TYPES),
        "target_mastery": target_mastery,
        "defects": {a: round(d, 3) for a, d in defects.items()},
        "candidate_kps": [target] + list(anc.keys()),
        "mastery_override": override,
        "source": "synthetic-defect-model",
    })
dump_jsonl(OUT / "trace_cases.jsonl", trace_rows)

# 2) 合成学生状态
kps_all = [k for k in kg.nodes if kg.direct_prereqs(k)]
student_rows = []
student_states = []
for i in range(1000):
    chosen = rng.sample(kps_all, 24)
    states = {}
    for kp in chosen:
        states[kp] = {
            "p": rng.uniform(0.45, 0.75),
            "S": rng.uniform(1.0, 4.0),
            "D": rng.uniform(3.0, 7.0),
        }
    student_id = f"syn-student-{i + 1:04d}"
    student_rows.append({
        "id": student_id,
        "kp_count": len(chosen),
        "days": 90,
        "initial_state": {kp: {k: round(v, 4) for k, v in st.items()}
                          for kp, st in states.items()},
        "source": "synthetic-student",
    })
    student_states.append((student_id, chosen, states))
dump_jsonl(OUT / "students.jsonl", student_rows)

# 3) 合成复习事件：每个学生 90 天、FSRS 间隔调度
event_rows = []
review_event_limit = 180000
for student_id, chosen, states in student_states:
    runtime = {kp: dict(states[kp], last=-1, next=0, reps=0) for kp in chosen}
    for day in range(90):
        for kp in chosen:
            st = runtime[kp]
            if st["next"] > day:
                continue
            elapsed = max(0, day - st["last"]) if st["last"] >= 0 else 0
            r_before = fsrs_retrievability(elapsed, st["S"])
            success = rng.random() < min(0.95, 0.05 + 0.82 * r_before)
            grade = 4 if (success and r_before > 0.9) else (3 if success else 1)
            s_after, d_after = fsrs_update(st["S"], st["D"], grade, r_before)
            p_after = bkt_update(st["p"], success)
            interval = interval_for(s_after)
            event_rows.append({
                "student_id": student_id,
                "day": day,
                "kp": kp,
                "grade": grade,
                "correct": 1 if success else 0,
                "r_before": round(r_before, 4),
                "stability_after": round(s_after, 3),
                "difficulty_after": round(d_after, 3),
                "mastery_after": round(p_after, 4),
                "interval_days": round(interval, 2),
                "source": "synthetic-review",
            })
            if len(event_rows) >= review_event_limit:
                break
            st.update(p=p_after, S=s_after, D=d_after, last=day,
                      reps=st["reps"] + 1)
            st["next"] = day + max(1, int(round(interval)))
        if len(event_rows) >= review_event_limit:
            break
    if len(event_rows) >= review_event_limit:
        break
dump_jsonl(OUT / "review_events.jsonl", event_rows)

# 4) 合成检索查询变体（标签仍使用原题的主知识点；只用于压力测试）
rows = list(conn.execute("SELECT id,subject,stem,kp_primary FROM questions ORDER BY id"))
query_rows = []
for r in rows:
    stem = r["stem"].strip()
    variants = [
        ("original", stem),
        ("prefix", "请解答：" + stem),
        ("no_question_mark", stem.replace("？", "。")),
        ("plain_math", stem.replace("$", "")),
        ("short", stem[:min(len(stem), 80)]),
        ("suffix", stem + "（请写出过程）"),
        ("sentence_strip", stem.replace("已知", "设")),
        ("request_strip", stem.replace("请", "")),
    ]
    for kind, text in variants:
        if len(text) < 6:
            continue
        query_rows.append({
            "id": f"syn-query-{len(query_rows) + 1:05d}",
            "question_id": r["id"],
            "subject": r["subject"],
            "query": text,
            "expected_kp": r["kp_primary"],
            "variant": kind,
            "source": "synthetic-surface-variant",
        })
dump_jsonl(OUT / "retrieval_queries.jsonl", query_rows[:2000])

meta = {
    "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    "seed": SEED,
    "trace_cases": len(trace_rows),
    "students": len(student_rows),
    "review_events": len(event_rows),
    "retrieval_queries": len(query_rows[:2000]),
    "note": "全部为程序合成数据，不是真实学生记录，不能用于宣称真实教学效果。",
}
(OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(meta, ensure_ascii=False, indent=2))
