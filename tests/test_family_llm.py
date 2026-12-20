# -*- coding: utf-8 -*-
"""模型扩展题型的验证、确认和运行测试。"""

import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from cuoti.core import db
from cuoti.core import diagnostics as dx
from cuoti.core import family_llm
from cuoti.core.counterexamples import Invalid
from cuoti.core.family_llm import FamilySpec, build_family, eval_num, validate_family


SPEC = {
    "subject": "测试学科",
    "name": "平均数",
    "kp": "",
    "unit": "元/个",
    "fields": ["数量", "总价"],
    "default": [4, 20],
    "pools": [[2, 4, 8], [10, 20, 40]],
    "valid": "x1 >= 2 and x2 >= 0",
    "standard_name": "总价除以数量",
    "standard": "x2 / x1",
    "wrong": [
        {"name": "数量少算一个", "expression": "x2 / (x1 - 1)"},
        {"name": "数量多算一个", "expression": "x2 / (x1 + 1)"},
    ],
    "question": "有 {0} 个物品，总价 {1} 元，平均每个多少元？",
    "transfer": "把 {0} 份物品分成 {1} 元，每份多少？",
    "explain": "总价 {1} 除以数量 {0}",
    "constraint": "数量至少为 2，总价非负",
}


class ExpressionTest(unittest.TestCase):
    def test_safe_arithmetic(self):
        env = {"x1": Fraction(4), "x2": Fraction(20)}
        self.assertEqual(eval_num("x2 / x1", env), 5)
        self.assertEqual(eval_num("floor(x2 / x1)", env), 5)

    def test_rejects_code_and_attributes(self):
        with self.assertRaises(Exception):
            eval_num("__import__('os').getcwd()", {})
        with self.assertRaises(Exception):
            eval_num("x1.real", {"x1": Fraction(1)})


class FamilySpecTest(unittest.TestCase):
    def test_validate_and_build(self):
        spec = FamilySpec.model_validate(SPEC)
        report = validate_family(spec, "5")
        self.assertEqual(report.standard_at_default, "5")
        self.assertTrue(report.reference_checked)
        self.assertEqual(report.rules, ("总价除以数量", "数量少算一个", "数量多算一个"))
        family = build_family(spec)
        self.assertEqual(str(family.predict((4, 20))[0]), "5")
        self.assertNotEqual(family.predict((4, 20))[1], family.predict((4, 20))[0])

    def test_rejects_indistinguishable_wrong_rule(self):
        raw = {
            **SPEC,
            "wrong": [
                {"name": "错误一", "expression": "x2 / (x1 - 1)"},
                {"name": "错误二", "expression": "x2 / x1 * (x1 / (x1 - 1))"},
            ],
        }
        with self.assertRaises(Exception):
            validate_family(FamilySpec.model_validate(raw))

    def test_approx_family_supports_irrational_expression(self):
        raw = {
            **SPEC,
            "name": "圆面积",
            "approx": True,
            "unit": "平方厘米",
            "fields": ["半径"],
            "default": [2],
            "pools": [[1, 2, 3, 4]],
            "valid": "x1 >= 1",
            "standard_name": "半径平方乘圆周率",
            "standard": "pi * x1 ** 2",
            "wrong": [
                {"name": "忘记乘二分之一", "expression": "pi * x1 ** 2 / 2"},
                {"name": "忘记平方", "expression": "pi * x1"},
            ],
            "question": "半径为 {0} 的圆面积是多少？",
            "transfer": "一个半径 {0} 的圆形场地面积是多少？",
            "explain": "圆面积为 π × 半径²",
            "constraint": "半径为正整数",
        }
        spec = FamilySpec.model_validate(raw)
        report = validate_family(spec, "12.5664")
        self.assertTrue(report.reference_checked)
        family = build_family(spec)
        self.assertAlmostEqual(family.predict((2,))[0], 12.566370614, places=6)
        # 两种错误式在默认参数下都与标准结果不同，且彼此不同。
        self.assertNotAlmostEqual(family.predict((2,))[0], family.predict((2,))[1])
        self.assertNotAlmostEqual(family.predict((2,))[0], family.predict((2,))[2])


class FamilyLifecycleTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "app.db"
        db.init_db(self.path)
        self.conn = db.get_conn(self.path)
        self.addCleanup(self.conn.close)

    def test_propose_confirm_and_use(self):
        spec = FamilySpec.model_validate(SPEC)
        with (
            patch.object(family_llm.llm, "status", return_value={"enabled": True}),
            patch.object(family_llm.llm, "chat_json", return_value={**SPEC, "subject": "", "name": ""}),
        ):
            proposal = family_llm.propose(
                self.conn,
                {"subject": "测试学科", "topic": "平均数", "example": "4 个物品总价 20 元", "answer": "5"},
            )
        self.assertTrue(proposal["validation"]["reference_checked"])
        self.assertEqual(proposal["spec"]["subject"], "测试学科")
        self.assertEqual(proposal["spec"]["name"], "平均数")
        self.assertFalse(self.conn.execute("SELECT 1 FROM llm_families").fetchone())

        saved = family_llm.confirm(self.conn, {"spec": proposal["spec"]})
        self.conn.commit()
        self.assertTrue(saved["id"].startswith("llm_"))
        catalog = dx.catalog(self.conn)
        item = next(t for t in catalog["topics"] if t["id"] == saved["id"])
        self.assertTrue(item["custom"])
        self.assertEqual(item["subject"], "测试学科")

        run = dx.start(self.conn, {"topic": saved["id"], "params": item["params"], "answer": "5"})
        self.assertEqual(run["name"], "平均数")
        self.assertEqual(run["subject"], "测试学科")
        self.assertEqual(run["changes"], ["数量从 4 改为 5"])
        self.assertIn("possibilities", run)

    def test_match_question_to_dynamic_family(self):
        saved = family_llm.confirm(self.conn, {"spec": SPEC})
        self.conn.commit()
        question = {"id": "Q9001", "subject": "测试学科", "stem": "4 个物品总价 20 元，平均每个多少元？"}
        with (
            patch.object(family_llm.llm, "status", return_value={"enabled": True}),
            patch.object(
                family_llm.llm,
                "chat_json",
                return_value={"topic": saved["id"], "params": [4, 20]},
            ),
        ):
            match = family_llm.match_question(self.conn, question)
        self.assertEqual(match["topic"], saved["id"])
        self.assertEqual(match["params"], [4, 20])
        self.assertEqual(match["name"], "平均数")

    def test_match_result_is_cached(self):
        saved = family_llm.confirm(self.conn, {"spec": SPEC})
        self.conn.commit()
        question = {"id": "Q9002", "subject": "测试学科", "stem": "4 个物品总价 20 元，平均每个多少元？"}
        with (
            patch.object(family_llm.llm, "status", return_value={"enabled": True, "model": "test"}),
            patch.object(
                family_llm.llm,
                "chat_json",
                return_value={"topic": saved["id"], "params": [4, 20]},
            ) as chat,
        ):
            first = family_llm.match_question(self.conn, question)
        with (
            patch.object(family_llm.llm, "status", return_value={"enabled": True, "model": "test"}),
            patch.object(family_llm.llm, "chat_json", side_effect=AssertionError("缓存未命中")) as second,
        ):
            cached = family_llm.match_question(self.conn, question)
        self.assertEqual(first["params"], cached["params"])
        self.assertTrue(cached["cached"])
        self.assertEqual(chat.call_count, 1)
        self.assertEqual(second.call_count, 0)

    def test_disable_hides_family_and_rejects_start(self):
        from cuoti.core import diagnostics as dx

        saved = family_llm.confirm(self.conn, {"spec": SPEC})
        self.conn.commit()
        family_llm.set_enabled(self.conn, saved["id"], False)
        self.conn.commit()
        self.assertFalse(family_llm.accepted_families(self.conn)[saved["id"]].enabled)
        self.assertFalse(any(t["id"] == saved["id"] for t in dx.catalog(self.conn)["topics"]))
        with self.assertRaises(Invalid):
            dx.start(self.conn, {"topic": saved["id"], "params": SPEC["default"], "answer": "5"})

    def test_update_family_versions_spec(self):
        saved = family_llm.confirm(self.conn, {"spec": SPEC})
        self.conn.commit()
        updated = family_llm.update_family(
            self.conn,
            {"id": saved["id"], "spec": {**SPEC, "name": "平均数（修订）"}},
        )
        self.conn.commit()
        self.assertEqual(updated["version"], 2)
        rows = self.conn.execute(
            "SELECT version, spec FROM llm_family_versions WHERE id=? ORDER BY version",
            (saved["id"],),
        ).fetchall()
        self.assertEqual([row["version"] for row in rows], [1, 2])
        self.assertEqual(family_llm.accepted_families(self.conn)[saved["id"]].name, "平均数（修订）")

    def test_history_and_rollback(self):
        saved = family_llm.confirm(self.conn, {"spec": SPEC})
        self.conn.commit()
        family_llm.update_family(
            self.conn,
            {"id": saved["id"], "spec": {**SPEC, "name": "平均数（第二版）"}},
        )
        self.conn.commit()
        versions = family_llm.list_versions(self.conn, saved["id"])
        self.assertEqual([item["version"] for item in versions], [2, 1])
        restored = family_llm.rollback(self.conn, {"id": saved["id"], "version": 1})
        self.conn.commit()
        self.assertEqual(restored["version"], 3)
        self.assertEqual(family_llm.accepted_families(self.conn)[saved["id"]].name, SPEC["name"])

    def test_duplicate_name_rejected(self):
        first = family_llm.confirm(self.conn, {"spec": SPEC})
        self.conn.commit()
        with self.assertRaises(Invalid):
            family_llm.confirm(self.conn, {"spec": SPEC})
        self.assertTrue(first["id"].startswith("llm_"))

    def test_no_model_message(self):
        with patch.object(family_llm.llm, "status", return_value={"enabled": False}):
            with self.assertRaises(Invalid):
                family_llm.propose(self.conn, {"subject": "测试学科", "topic": "平均数"})


if __name__ == "__main__":
    unittest.main()
