# -*- coding: utf-8 -*-
"""文本/证明题的模型评分流程测试。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cuoti.core import db, rubric_llm
from cuoti.core.counterexamples import Invalid


SPEC = {
    "subject": "操作系统",
    "name": "进程与线程",
    "question": "简述进程和线程的区别。",
    "contrast": "从地址空间和调度单位两个角度比较进程与线程。",
    "transfer": "一个程序同时处理多个网络请求，选择多进程还是多线程？说明理由。",
    "reference_answer": "进程是资源分配单位，线程是调度单位；线程共享进程地址空间，切换开销更小。",
    "rubric": ["区分资源分配与调度单位", "说明地址空间是否共享", "说明切换或并发代价"],
    "contrast_guide": {
        "reference_answer": "同进程的线程共享地址空间，线程是调度单位。",
        "rubric": ["说明共享关系", "指出调度单位"],
    },
    "transfer_guide": {
        "reference_answer": "根据是否要求故障隔离与共享数据作出选择。",
        "rubric": ["给出选择", "比较隔离与共享开销"],
    },
    "misconceptions": [
        {"name": "线程拥有独立地址空间", "description": "误以为同一进程内的线程各有独立地址空间。"},
        {"name": "进程是调度单位", "description": "把进程和线程的调度角色说反。"},
    ],
}


class RubricFlowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        path = Path(self.tmp.name) / "app.db"
        db.init_db(path)
        self.conn = db.get_conn(path)
        self.addCleanup(self.conn.close)

    def test_propose_confirm_and_three_stage_flow(self):
        with (
            patch.object(rubric_llm.llm, "status", return_value={"enabled": True}),
            patch.object(rubric_llm.llm, "chat_json", return_value=SPEC),
        ):
            proposal = rubric_llm.propose(
                self.conn,
                {"subject": "操作系统", "topic": "进程与线程", "example": "简述进程和线程的区别"},
            )
        self.assertEqual(proposal["spec"]["name"], "进程与线程")
        self.assertFalse(self.conn.execute("SELECT 1 FROM llm_rubrics").fetchone())

        saved = rubric_llm.confirm(self.conn, {"spec": proposal["spec"]})
        self.conn.commit()
        self.assertTrue(saved["id"].startswith("rubric_"))
        catalog = rubric_llm.catalog(self.conn)
        self.assertEqual(catalog["topics"][0]["name"], "进程与线程")

        initial = {"verdict": "misconception", "misconception": "线程拥有独立地址空间", "reason": "把线程说成独立地址空间。"}
        contrast = {"verdict": "standard", "misconception": "", "reason": "区分了资源分配和调度单位。"}
        transfer = {"verdict": "standard", "misconception": "", "reason": "给出了多线程共享地址空间的理由。"}
        with (
            patch.object(rubric_llm.llm, "status", return_value={"enabled": True}),
            patch.object(rubric_llm.llm, "chat_json", side_effect=[initial, initial, contrast, contrast, transfer, transfer]),
        ):
            run = rubric_llm.start(self.conn, {"topic": saved["id"], "answer": "线程有独立地址空间。"})
            self.assertEqual(run["phase"], "contrast")
            self.assertEqual(run["history"][0]["judgment"]["verdict"], "misconception")
            run = rubric_llm.answer(self.conn, run["id"], {"revision": run["revision"], "answer": "线程共享地址空间，但调度单位不同。"})
            self.assertEqual(run["phase"], "transfer")
            run = rubric_llm.answer(self.conn, run["id"], {"revision": run["revision"], "answer": "选择多线程，因为共享地址空间且创建成本更低。"})
        self.assertEqual(run["phase"], "done")
        self.assertEqual(run["reference_answer"], SPEC["reference_answer"])
        with self.assertRaises(rubric_llm.Stale):
            rubric_llm.answer(self.conn, run["id"], {"revision": run["revision"], "answer": "重复提交"})

    def test_unknown_misconception_is_downgraded(self):
        with (
            patch.object(rubric_llm.llm, "status", return_value={"enabled": True}),
            patch.object(rubric_llm.llm, "chat_json", return_value=SPEC),
        ):
            spec = rubric_llm.propose(self.conn, {"subject": "操作系统", "topic": "进程与线程"})["spec"]
        saved = rubric_llm.confirm(self.conn, {"spec": spec})
        self.conn.commit()
        bad = {"verdict": "misconception", "misconception": "不存在的误解", "reason": "模型给错名称"}
        with (
            patch.object(rubric_llm.llm, "status", return_value={"enabled": True}),
            patch.object(rubric_llm.llm, "chat_json", return_value=bad),
        ):
            run = rubric_llm.start(self.conn, {"topic": saved["id"], "answer": "线程有独立地址空间。"})
        judgment = run["history"][0]["judgment"]
        self.assertEqual(judgment["verdict"], "unclear")
        self.assertEqual(judgment["misconception"], "")

    def test_update_rubric_versions_spec(self):
        with (
            patch.object(rubric_llm.llm, "status", return_value={"enabled": True}),
            patch.object(rubric_llm.llm, "chat_json", return_value=SPEC),
        ):
            spec = rubric_llm.propose(self.conn, {"subject": "操作系统", "topic": "进程与线程"})["spec"]
        saved = rubric_llm.confirm(self.conn, {"spec": spec})
        self.conn.commit()
        updated = rubric_llm.update_rubric(
            self.conn,
            {"id": saved["id"], "spec": {**spec, "name": "进程与线程（修订）"}},
        )
        self.conn.commit()
        self.assertEqual(updated["version"], 2)
        rows = self.conn.execute(
            "SELECT version FROM llm_rubric_versions WHERE id=? ORDER BY version",
            (saved["id"],),
        ).fetchall()
        self.assertEqual([row["version"] for row in rows], [1, 2])
        self.assertIn("进程与线程（修订）", [r["name"] for r in rubric_llm.list_rubrics(self.conn)])

    def test_history_and_rollback(self):
        spec = rubric_llm.RubricSpec.model_validate(SPEC)
        saved = rubric_llm.confirm(self.conn, {"spec": spec.model_dump()})
        self.conn.commit()
        rubric_llm.update_rubric(
            self.conn,
            {"id": saved["id"], "spec": {**spec.model_dump(), "name": "进程与线程（第二版）"}},
        )
        self.conn.commit()
        versions = rubric_llm.list_versions(self.conn, saved["id"])
        self.assertEqual([item["version"] for item in versions], [2, 1])
        restored = rubric_llm.rollback(self.conn, {"id": saved["id"], "version": 1})
        self.conn.commit()
        self.assertEqual(restored["version"], 3)
        self.assertIn("进程与线程", [r["name"] for r in rubric_llm.list_rubrics(self.conn)])

    def test_disable_hides_and_rejects_new_run(self):
        with (
            patch.object(rubric_llm.llm, "status", return_value={"enabled": True}),
            patch.object(rubric_llm.llm, "chat_json", return_value=SPEC),
        ):
            spec = rubric_llm.propose(self.conn, {"subject": "操作系统", "topic": "进程与线程"})["spec"]
        saved = rubric_llm.confirm(self.conn, {"spec": spec})
        self.conn.commit()
        rubric_llm.set_enabled(self.conn, saved["id"], False)
        self.conn.commit()
        self.assertFalse(any(t["id"] == saved["id"] for t in rubric_llm.catalog(self.conn)["topics"]))
        with self.assertRaises(Invalid):
            rubric_llm.start(self.conn, {"topic": saved["id"], "answer": "线程有独立地址空间。"})

    def test_criteria_missing_downgrades_standard(self):
        with (
            patch.object(rubric_llm.llm, "status", return_value={"enabled": True}),
            patch.object(rubric_llm.llm, "chat_json", return_value=SPEC),
        ):
            spec = rubric_llm.propose(self.conn, {"subject": "操作系统", "topic": "进程与线程"})["spec"]
        saved = rubric_llm.confirm(self.conn, {"spec": spec})
        self.conn.commit()
        judged = {
            "verdict": "standard",
            "misconception": "",
            "reason": "看起来正确",
            "criteria": [{"criterion": "指出调度单位", "status": "missing", "evidence": ""}],
        }
        with (
            patch.object(rubric_llm.llm, "status", return_value={"enabled": True}),
            patch.object(rubric_llm.llm, "chat_json", return_value=judged),
        ):
            run = rubric_llm.start(self.conn, {"topic": saved["id"], "answer": "线程是调度单位。"})
        self.assertEqual(run["history"][0]["judgment"]["verdict"], "unclear")

    def test_disagreement_between_two_passes_is_unclear(self):
        spec = rubric_llm.RubricSpec.model_validate(SPEC)
        saved = rubric_llm.confirm(self.conn, {"spec": spec.model_dump()})
        self.conn.commit()
        first = {"verdict": "misconception", "misconception": "线程拥有独立地址空间", "reason": "第一次认为符合误解。"}
        second = {"verdict": "standard", "misconception": "", "reason": "第二次认为符合标准。"}
        with (
            patch.object(rubric_llm.llm, "status", return_value={"enabled": True, "model": "test"}),
            patch.object(rubric_llm.llm, "chat_json", side_effect=[first, second]),
        ):
            run = rubric_llm.start(self.conn, {"topic": saved["id"], "answer": "线程有独立地址空间。"})
        judgment = run["history"][0]["judgment"]
        self.assertEqual(judgment["verdict"], "unclear")
        self.assertTrue(judgment["double_checked"])

    def test_requires_model(self):
        with (
            patch.object(rubric_llm.llm, "status", return_value={"enabled": True}),
            patch.object(rubric_llm.llm, "chat_json", return_value=SPEC),
        ):
            spec = rubric_llm.propose(self.conn, {"subject": "操作系统", "topic": "进程与线程"})["spec"]
        saved = rubric_llm.confirm(self.conn, {"spec": spec})
        self.conn.commit()
        with patch.object(rubric_llm.llm, "status", return_value={"enabled": False}):
            with self.assertRaises(Invalid):
                rubric_llm.start(self.conn, {"topic": saved["id"], "answer": "线程有独立地址空间。"})


if __name__ == "__main__":
    unittest.main()
