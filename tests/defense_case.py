"""答辩案例复算。固定输入和初始库，使用项目真实接口，比较三种查询扩展条件。"""

import json
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
import app
import engine
import storage

focus = "复合函数求导"
prerequisite = "幂函数求导"
original_query = engine.query


def no_chain_words(text, subject):
    # 不改变分词、评分、图谱、其余扩展规则或数据。
    return original_query(text, subject).replace("复合函数 链式法则", "")


def restricted_query(text, subject):
    # 只在实验组内附加任务词条件，不改写引擎的默认规则。
    if any(term in engine.norm(text) for term in ("求导", "导数")):
        return original_query(text, subject)
    return no_chain_words(text, subject)


def compare(text, graph):
    with patch.object(engine, "query", no_chain_words):
        baseline = engine.retrieve(text, graph)
    with patch.object(engine, "query", restricted_query):
        restricted = engine.retrieve(text, graph)
    current = engine.retrieve(text, graph)
    return {
        "题干": text,
        "去掉复合函数与链式法则两词": baseline[:2],
        "原系统": current[:2],
        "实验组（需出现求导或导数）": restricted[:2],
    }


def run(directory):
    with (
        patch.object(storage, "DB", Path(directory) / "case.db"),
        TestClient(app.main) as client,
    ):
        storage.init()
        with storage.database() as c:
            graph = storage.graph(c, "数学")
        assert len(graph) == 20
        source = (root / "samples" / "求导错题.png").read_bytes()
        imported = client.post(
            "/api/import",
            data={"sub": "数学"},
            files={"file": ("questions.png", source, "image/png")},
        )
        imported.raise_for_status()
        preview = client.post(
            "/api/preview", json={"sub": "数学", "text": imported.json()["text"]}
        )
        preview.raise_for_status()
        sample = preview.json()
        assert len(sample) == 2
        rows = [{"text": x["text"], "answer": x["answer"]} for x in sample]
        comparisons = [compare(row["text"], graph) for row in rows]
        comparisons.append(compare("求(3x+1)²在[0,1]上的定积分。", graph))
        assert [r["实验组（需出现求导或导数）"][0]["name"] for r in comparisons] == [
            focus,
            prerequisite,
            "定积分",
        ]
        baseline = "去掉复合函数与链式法则两词"
        assert [r[baseline][0]["name"] for r in comparisons] == [
            prerequisite,
            prerequisite,
            "定积分",
        ]
        # 保留积分题的误判作为反例，避免代码改动后继续引用过时的结论。
        assert [r["原系统"][0]["name"] for r in comparisons] == [
            focus,
            prerequisite,
            focus,
        ]
        assert [r["score"] for r in comparisons[0][baseline]] == [2.910, 2.834]
        assert [r["score"] for r in comparisons[0]["原系统"]] == [3.717, 2.886]
        saved = client.post(
            "/api/questions", json={"sub": "数学", "kind": "错题", "items": rows}
        )
        saved.raise_for_status()
        first, second = saved.json()
        assert (first["topic"], second["topic"]) == (focus, prerequisite)
        detail = client.get("/api/trace/" + str(first["id"])).json()
        assert detail["chain"] == [prerequisite, focus]
        assert [r["score"] for r in detail["candidates"][1:4]] == [0.657, 0.343, 0.314]
        mark = client.post("/api/grade", json={"id": first["id"], "grade": 2})
        mark.raise_for_status()
        with storage.database() as c:
            history = [
                dict(row)
                for row in c.execute(
                    "SELECT action, grade, before, after FROM event WHERE sub=? AND topic=? ORDER BY rowid",
                    ("数学", focus),
                )
            ]
        assert [round(row["after"], 3) for row in history] == [0.133, 0.020, 0.194]
        result = mark.json()
        assert abs(result["mastery"] - 0.19401869158878504) < 1e-6
        assert result["stability"] == 1.8
        schedule = {}
        today = date.fromisoformat(first["last"])
        for p in [result["mastery"], 0.80]:
            s, due = engine.schedule(first, 2, today, p)
            schedule[f"更新后的掌握估计 {p:.3f}"] = {
                "稳定性": s,
                "间隔天数": (date.fromisoformat(due) - today).days,
            }
        assert [r["间隔天数"] for r in schedule.values()] == [1, 2]
        tomorrow = client.post("/api/plan", json={"sub": "数学", "offset": 1})
        tomorrow.raise_for_status()
        assert first["id"] in [q["id"] for q in tomorrow.json()["tasks"]]
        return {
            "说明": "课程开发自查，仅描述选定输入的程序输出。对照在临时库运行，未修改应用。第三题用于检查积分与求导的区分。",
            "OCR": imported.json()["text"],
            "检索对照": comparisons,
            "先修排序": detail["candidates"],
            "复合函数求导的状态记录": history,
            "排期对照（0.8 为假设值）": schedule,
        }


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(run(tmp), ensure_ascii=False, indent=2))
