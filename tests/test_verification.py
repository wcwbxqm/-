"""验证真值样例、条件保留和跨阶段的判分。"""

import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cuoti.core import db
from cuoti.core import diagnostics as dx
from cuoti.core import family_llm as numeric
from cuoti.core import rubric_llm as text
from cuoti.core.counterexamples import Invalid, from_question, transfer

RECT = {
    "subject": "数学",
    "name": "长方形面积",
    "unit": "平方厘米",
    "fields": ["长", "宽"],
    "default": [2, 2],
    "pools": [[2, 3, 4], [2, 3, 4]],
    "valid": "x1 > 0 and x2 > 0",
    "standard_name": "长乘宽",
    "standard": "x1*x2",
    "wrong": [{"name": "求周长", "expression": "2*(x1+x2)"}, {"name": "求长宽之差", "expression": "x1-x2"}],
    "question": "长方形长 {0} 厘米、宽 {1} 厘米，面积是多少？",
    "transfer": "长为 {0} 厘米，宽为 {1} 厘米的长方形纸片面积是多少？",
    "explain": "长方形面积为长与宽的乘积",
    "constraint": "长和宽都必须大于零",
}
CIRCLE = {
    "subject": "数学",
    "name": "圆面积",
    "unit": "平方厘米",
    "fields": ["半径"],
    "approx": True,
    "default": [2],
    "pools": [[1, 2, 3, 4, 5, 6]],
    "valid": "x1 >= 1",
    "standard_name": "半径平方乘圆周率",
    "standard": "pi*x1**2",
    "wrong": [{"name": "取半圆", "expression": "pi*x1**2/2"}, {"name": "忘记平方", "expression": "pi*x1"}],
    "question": "半径为 {0} 的圆面积是多少？",
    "transfer": "一个半径 {0} 的圆形场地面积是多少？",
    "explain": "圆面积为 π × 半径²",
    "constraint": "半径为正整数",
}
CUSTOM = dict(
    RECT,
    name="组合计数",
    fields=["行", "列"],
    unit="个",
    question="共 {0} 行，每行 {1} 个，有多少个？",
    transfer="有 {0} 排，每排 {1} 张桌子，共几张？",
    explain="总数为行数与列数的乘积",
)
REFS = [{"params": [2, 2], "answer": "4"}, {"params": [3, 2], "answer": "6"}]


class VerificationTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "test.db"
        db.init_db(path)
        self.conn = db.get_conn(path)
        self.addCleanup(self.conn.close)

    def save(self, spec):
        return numeric.confirm(self.conn, {"spec": spec})["id"]

    def test_wrong_area_passes_first_example_only(self):
        bad = numeric.FamilySpec.model_validate(dict(RECT, standard="x1+x2"))
        with self.assertRaises(Invalid):
            numeric.validate_family(bad, "4")
        with self.assertRaises(Invalid):
            self.save(bad.model_dump())
        self.assertEqual(self.conn.execute("SELECT count(*) FROM llm_families").fetchone()[0], 0)

    def test_two_independent_examples_through_save_and_update(self):
        with self.assertRaises(Invalid):
            self.save(CUSTOM)
        for refs in (REFS[:1], REFS[:1] * 2, [REFS[0], dict(REFS[1], answer="5")]):
            with self.assertRaises(Invalid):
                self.save(dict(CUSTOM, references=refs))
        spec = dict(CUSTOM, references=REFS)
        topic = self.save(spec)
        with self.assertRaises(Invalid):
            numeric.update_family(self.conn, {"id": topic, "spec": dict(spec, standard="x1+x2")})
        self.assertEqual(numeric.list_families(self.conn)[0]["version"], 1)

    def test_model_does_not_supply_its_own_answers(self):
        draft = dict(CUSTOM, references=REFS)
        with (
            patch.object(numeric.llm, "status", return_value={"enabled": True}),
            patch.object(numeric.llm, "chat_json", return_value=draft),
        ):
            proposal = numeric.propose(self.conn, {"subject": "数学", "topic": "组合计数", "answer": "4"})
        self.assertEqual(proposal["spec"]["references"], REFS[:1])
        case = proposal["validation"]["challenges"][0]
        self.assertNotEqual(case["params"], [2, 2])
        self.assertNotIn("answer", case)
        self.assertEqual(len(proposal["validation"]["challenges"]), 1)

    def test_template_cannot_hide_a_variable(self):
        with self.assertRaises(Invalid):
            self.save(dict(RECT, transfer="长为 {0} 的纸片，面积是多少？"))

    def test_only_single_resistor(self):
        base = "电源电动势 6 V、内阻 1 Ω，外接 5 Ω "
        for extra in (
            "电阻和另一个 5 Ω 电阻，两电阻并联，求电源总电流。",
            "电阻与另一电阻串联。",
            "电阻两个，求电流。",
        ):
            self.assertIsNone(from_question({"id": "x", "subject": "物理", "stem": base + extra}))
        self.assertEqual(
            from_question({"id": "x", "subject": "物理", "stem": base + "电阻，求电流。"})["params"],
            (6, 1, 5),
        )

    def test_dropped_condition_in_dynamic_match(self):
        topic = self.save(RECT)
        q = {
            "id": "test",
            "subject": "数学",
            "stem": "长方形长 3 厘米、宽 2 厘米，挖掉 1 平方厘米后面积是多少？",
        }
        with (
            patch.object(numeric.llm, "status", return_value={"enabled": True}),
            patch.object(numeric.llm, "chat_json", return_value={"topic": topic, "params": [3, 2]}),
            self.assertRaises(Invalid),
        ):
            numeric.match_question(self.conn, q)
        with patch.object(dx, "get_question", return_value=q), self.assertRaises(Invalid):
            dx.start(self.conn, {"topic": topic, "params": [3, 2], "qid": "test", "answer": "5"})

    def test_circle_can_reach_delayed_test(self):
        topic = self.save(CIRCLE)
        run = dx.start(self.conn, {"topic": topic, "params": [2], "answer": "12.5664"})
        for phase in ("probe", "transfer", "delayed"):
            self.assertEqual(run["phase"], phase)
            (radius,) = dx._load(self.conn, run["id"])[1]["next"]
            value = f"{math.pi * radius**2:.5f}"
            run = dx.answer(self.conn, run["id"], {"revision": run["revision"], "answer": value})
            if phase == "transfer":
                self.assertEqual(run["phase"], "waiting")
                self.conn.execute("UPDATE diagnostic_runs SET due='2000-01-01' WHERE id=?", (run["id"],))
                run = dx.detail(self.conn, run["id"])
        self.assertEqual(run["phase"], "done")

    def test_fraction_and_close_wrong_answers(self):
        spec = numeric.FamilySpec.model_validate(
            dict(
                CIRCLE,
                name="倒数练习",
                standard="1/x1",
                approx=False,
                fields=["整数"],
                question="求正整数 {0} 的倒数。",
                transfer="数字 {0} 的倒数是多少？",
                wrong=[{"name": "取相反数", "expression": "-x1"}, {"name": "取原数", "expression": "x1"}],
            )
        )
        f = numeric.build_family(spec)
        history = [{"params": (2,), "stage": "initial", "answer": "1/2"}]
        x = transfer(f, history)
        self.assertIsNotNone(x)
        self.assertTrue(dx._attempt(f, "transfer", x, "1/" + str(x[0]), "t")["correct"])
        close = numeric.FamilySpec.model_validate(
            dict(CIRCLE, wrong=[{"name": "误差过小", "expression": "pi*x1**2+0.00001"}, CIRCLE["wrong"][1]])
        )
        self.assertIsNone(
            transfer(numeric.build_family(close), [{"params": (2,), "stage": "initial", "answer": "12.5664"}])
        )
        with self.assertRaises(Invalid):
            numeric.validate_family(close)

    def test_different_guides_follow_stage_even_after_edit(self):
        spec = {
            "subject": "数学",
            "name": "正负数与不等式",
            "question": "同乘正数后不等号如何变化？",
            "contrast": "同乘负数后不等号如何变化？",
            "transfer": "同除以负数后不等号如何变化？",
            "reference_answer": "同乘正数，方向不变。",
            "rubric": ["正数条件", "方向保持"],
            "contrast_guide": {
                "reference_answer": "同乘负数，方向反转。",
                "rubric": ["负数条件", "方向改变"],
            },
            "transfer_guide": {
                "reference_answer": "除以负数相当于乘负倒数，方向反转。",
                "rubric": ["负倒数", "方向改变"],
            },
            "misconceptions": [
                {"name": "一律不变", "description": "忽略负数的影响"},
                {"name": "一律反转", "description": "未检查符号"},
            ],
        }
        topic = text.confirm(self.conn, {"spec": spec})["id"]
        submitted = []

        def judge(system, user, **kwargs):
            p = json.loads(user)
            submitted.append((p["stage"], p["reference_answer"], p["rubric"]))
            return {
                "verdict": "standard",
                "reason": "逐条满足",
                "criteria": [
                    {"criterion": c, "status": "met", "evidence": p["student_answer"]} for c in p["rubric"]
                ],
            }

        with (
            patch.dict("os.environ", {"RUBRIC_DOUBLE_CHECK": "1"}),
            patch.object(text.llm, "status", return_value={"enabled": True}),
            patch.object(text.llm, "chat_json", side_effect=judge),
        ):
            run = text.start(self.conn, {"topic": topic, "answer": spec["reference_answer"]})
            self.assertNotIn("guides", run)
            self.assertNotIn("spec", run)
            text.update_rubric(
                self.conn, {"id": topic, "spec": dict(spec, contrast_guide=spec["transfer_guide"])}
            )
            for stage in ("contrast", "transfer"):
                run = text.answer(
                    self.conn,
                    run["id"],
                    {"revision": run["revision"], "answer": spec[stage + "_guide"]["reference_answer"]},
                )
        self.assertEqual(run["phase"], "done")
        self.assertEqual(len(submitted), 6)
        for i, stage in enumerate(("initial", "contrast", "transfer")):
            correct = spec if i == 0 else spec[stage + "_guide"]
            self.assertEqual(
                submitted[2 * i : 2 * i + 2], [(stage, correct["reference_answer"], correct["rubric"])] * 2
            )
            self.assertEqual(run["guides"][i]["reference_answer"], correct["reference_answer"])
            self.assertEqual(run["history"][i]["judgment"]["verdict"], "standard")

        old = {k: v for k, v in spec.items() if not k.endswith("_guide")}
        old["name"] = "旧版不等式"
        with self.assertRaises(Invalid):
            text.confirm(self.conn, {"spec": old})
        self.conn.execute("UPDATE llm_rubrics SET spec=? WHERE id=?", (json.dumps(old), topic))
        self.assertTrue(text.catalog(self.conn)["topics"][0]["shared_guide"])
        self.assertEqual(text._spec(self.conn, topic).guide("transfer").rubric, spec["rubric"])

    def test_candidates_avoid_noncomputable_parameters(self):
        spec = dict(
            CUSTOM,
            valid="x1 >= 1 and x2 >= 1",
            standard="x1/(x2-1)",
            references=[{"params": [2, 2], "answer": "2"}, {"params": [2, 3], "answer": "1"}],
        )
        topic = self.save(spec)
        run = dx.start(self.conn, {"topic": topic, "params": [2, 2], "answer": "2"})
        self.assertNotEqual(dx._load(self.conn, run["id"])[1]["next"][1], 1)

    def test_recheck_on_unseen_combination(self):
        spec = numeric.FamilySpec.model_validate(dict(RECT, standard="x1*x2+(x1-2)*(x2-2)"))
        numeric.validate_family(spec, "4")
        with self.assertRaises(Invalid):
            numeric.build_family(spec).predict((3, 4))

    def test_old_physics_units_and_added_constraints(self):
        for key, suffix in [
            ("array", "从0开始计数"),
            ("cache", "按字编址"),
            ("tlb", "有二级页表"),
            ("axis", "再向右平移2个单位"),
        ]:
            f = numeric.FAMILIES[key]
            self.assertIsNone(
                from_question({"id": "q", "subject": f.subject, "stem": f.prompt(f.default) + suffix})
            )

    def test_dynamic_units_must_match(self):
        topic = self.save(RECT)
        q = {"id": "test", "subject": "数学", "stem": "长方形长 3 米、宽 2 厘米，面积是多少？"}
        with patch.object(dx, "get_question", return_value=q), self.assertRaises(Invalid):
            dx.start(self.conn, {"topic": topic, "params": [3, 2], "qid": "test", "answer": "6"})

    def test_started_round_keeps_its_numeric_version(self):
        topic = self.save(RECT)
        run = dx.start(self.conn, {"topic": topic, "params": [2, 2], "answer": "4"})
        numeric.update_family(self.conn, {"id": topic, "spec": CIRCLE})
        self.assertEqual(dx.detail(self.conn, run["id"])["question"], run["question"])
        a, b = dx._load(self.conn, run["id"])[1]["next"]
        result = dx.answer(self.conn, run["id"], {"revision": 1, "answer": str(a * b)})
        self.assertTrue(result["evidence"][1]["correct"])
        self.assertEqual(result["name"], RECT["name"])

    def test_example_numbers_must_survive_proposal(self):
        with (
            patch.object(numeric.llm, "status", return_value={"enabled": True}),
            patch.object(numeric.llm, "chat_json", return_value=RECT),
            self.assertRaises(Invalid),
        ):
            numeric.propose(
                self.conn,
                {
                    "subject": "数学",
                    "topic": "长方形面积",
                    "example": "长方形长 4 厘米，宽 1 厘米，面积是多少？",
                    "answer": "4",
                },
            )

    def test_computer_science_cases_against_simulation(self):
        # 按实际搬移和循环队列逐格前进，避免重复使用被测公式。
        array = numeric.FAMILIES["array"]
        queue = numeric.FAMILIES["queue"]
        for size in range(3, 16):
            for i in range(size):
                items = list(range(size))
                after = items[:i] + items[i + 1 :]
                moved = sum(a != b for a, b in zip(items, after))
                for width in (1, 4, 8):
                    self.assertEqual(array.predict((size, i + 1, width))[0], moved * width)
                cursor = i
                for steps in range(size):
                    self.assertEqual(queue.predict((size, i, cursor))[0], steps)
                    cursor = 0 if cursor == size - 1 else cursor + 1

    def test_mixed_units_require_independent_examples(self):
        mixed = dict(RECT, question="长方形长 {0} 米、宽 {1} 厘米，面积是多少平方厘米？")
        with self.assertRaises(Invalid):
            self.save(mixed)

    def test_unsubstantiated_text_verdict_requires_review(self):
        # 简短的判分原始返回也不能跳过要点核对。
        spec = text.RubricSpec.model_validate(
            {
                "subject": "数学",
                "name": "定义域",
                "question": "分母为何不可以为零？",
                "contrast": "分子是否允许为零？",
                "transfer": "这个式子的定义域是什么？",
                "reference_answer": "分母不为零",
                "rubric": ["说明条件", "说明原因"],
                "misconceptions": [
                    {"name": "混淆分子", "description": "错误约束分子"},
                    {"name": "忽略分母", "description": "未约束分母"},
                ],
            }
        )
        payload = {"student_answer": "分母不为零"}
        for evidence in ("", "未出现的原文"):
            data = {
                "verdict": "standard",
                "reason": "正确",
                "criteria": [
                    {"criterion": key, "status": "met", "evidence": evidence} for key in spec.rubric
                ],
            }
            with patch.object(text.llm, "chat_json", return_value=data):
                self.assertEqual(text._ask_judge(spec, payload).verdict, "unclear")
