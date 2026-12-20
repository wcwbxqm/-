"""验证可执行错因、对照题、客观判分及隔日复测。"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cuoti.core import db, report
from cuoti.core import diagnostics as dx
from cuoti.core.counterexamples import (
    FAMILIES,
    Invalid,
    candidates,
    entropy,
    from_question,
    matching,
    number,
    select_probe,
    simple_example,
)
from cuoti.core.kg import KnowledgeGraph


class CounterexampleTest(unittest.TestCase):
    def test_reference_values_and_parse(self):
        expected = {
            "array": 3996,
            "queue": 3,
            "pipeline": 104,
            "cache": 2,
            "tlb": 120,
            "ipv4": 62,
            "axis": 2,
            "ohm": 1,
        }
        for key, f in FAMILIES.items():
            with self.subTest(key=key):
                self.assertEqual(len(f.predict(f.default)), len(f.rules))
                self.assertEqual(f.predict(f.default)[0], expected[key])
                q = {"subject": f.subject, "stem": f.prompt(f.default), "id": "Q999"}
                self.assertEqual(from_question(q), {"qid": "Q999", "topic": key, "params": f.default})
                self.assertIsNone(from_question({**q, "subject": "无关课程"}))

    def test_exact_numbers(self):
        self.assertEqual(number("−３/５"), number("-0.6"))
        self.assertNotEqual(number("0.33"), number("1/3"))
        for value in (True, None, "1/0", "abc", "2+3", "NaN", "4e5", 10**40):
            with self.assertRaises(Invalid):
                number(value)

    def test_one_change_and_information_gain(self):
        for f in FAMILIES.values():
            x = f.default
            for v in set(f.predict(x)):
                h = [{"params": x, "answer": str(v)}]
                rules = set(matching(f, h)) | {0}
                if len(rules) == 1:
                    rules = set(range(len(f.rules)))

                def gain(y, f=f, rules=rules):
                    p = f.predict(y)
                    return entropy([p[i] for i in rules])

                y = select_probe(f, h)
                self.assertEqual(sum(a != b for a, b in zip(x, y)), 1)
                self.assertAlmostEqual(gain(y), max(map(gain, candidates(f, x))))

    def test_counterexamples_disagree(self):
        for f in FAMILIES.values():
            for j in range(1, len(f.rules)):
                with self.subTest(name=f.rules[j]):
                    mini = simple_example(f, j, [])
                    y = f.check(mini["params"])
                    pred = f.predict(y)
                    self.assertEqual(str(pred[j]), mini["predicted"])
                    self.assertNotEqual(pred[0], pred[j])


class DiagnosticRunTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "practice.db"
        db.init_db(self.path)
        self.conn = db.get_conn(self.path)
        self.addCleanup(self.conn.close)
        self.clock = patch.object(dx, "now_str", return_value="2026-01-01 13:30:00")
        self.now = self.clock.start()
        self.addCleanup(self.clock.stop)

    def start(self, topic="array", answer="4000"):
        return dx.start(self.conn, {"topic": topic, "params": FAMILIES[topic].default, "answer": answer})

    def submit(self, run, answer):
        return dx.answer(self.conn, run["id"], {"revision": run["revision"], "answer": answer})

    def next_value(self, run):
        _, state = dx._load(self.conn, run["id"])
        self.assertNotIn(state["next"], [a["params"] for a in state["history"]])
        p = FAMILIES[run["topic"]].predict(state["next"])
        self.assertNotIn(p[0], p[1:])
        return str(p[0])

    def test_supported_scope(self):
        matches = {q["id"] for q in self.conn.execute("SELECT * FROM questions") if from_question(q)}
        self.assertEqual(
            matches, {"Q001", "Q023", "Q032", "Q122", "Q139", "Q141", "Q149", "Q150", "Q162", "Q163"}
        )
        for qid in matches:
            item = from_question(db.get_question(self.conn, qid))
            self.assertIn(item["topic"], FAMILIES)
        self.assertEqual(from_question(db.get_question(self.conn, "Q149"))["params"], (4, 16, 42))

    def test_same_wrong_answer_two_different_mechanisms(self):
        r = self.start()
        self.assertEqual(r["possibilities"], 2)
        self.assertEqual(r["changes"], ["删除位置从 1 改为 2"])
        self.assertNotIn("result", r)
        self.assertNotIn("solution", r["previous"][0])
        a = self.submit(r, "4000")
        b = self.submit(self.start(), "3996")
        self.assertIn("整张表", a["result"]["note"])
        self.assertIn("被删除", b["result"]["note"])
        self.assertEqual(b["contrast"]["mini"]["predicted"], "1")
        self.assertEqual(b["result"]["rows"][0]["values"], ["3996", "3992"])

    def test_correct_answer_can_mask_raw_subtraction(self):
        r = self.start("queue", "3")
        self.assertEqual(r["possibilities"], 3)
        self.assertEqual(r["changes"], ["队头 front从 5 改为 9"])
        b = self.submit(r, "-1")
        self.assertTrue(b["result"]["hidden"])
        self.assertIn("直接相减", b["result"]["note"])
        self.assertEqual(dx.stats(self.conn)["collision"], 1)

    def test_inconsistent_or_unmodelled_answer_is_inconclusive(self):
        for a, b in [("4000", "3992"), ("7777", "0")]:
            r = self.submit(self.start(answer=a), b)
            self.assertEqual(r["result"]["code"], "unknown")
            self.assertIsNone(r["contrast"])

    def test_no_duplicate_or_early_retest(self):
        before = db.mastery_map(self.conn)
        r = self.start()
        t = self.submit(r, "3996")
        with self.assertRaises(dx.Stale):
            self.submit(r, "3996")
        w = self.submit(t, self.next_value(t))
        self.assertEqual(w["due"], "2026-01-02 13:30:00")
        self.assertNotIn("question", w)
        self.assertEqual(dx.queue(self.conn, "物理"), [])
        self.assertEqual(db.mastery_map(self.conn), before)
        self.now.return_value = "2026-01-02 13:29:59"
        with self.assertRaises(dx.Stale):
            self.submit(w, "0")
        self.conn.commit()
        db.init_db(self.path)
        self.now.return_value = w["due"]
        delayed = dx.detail(self.conn, w["id"])
        self.assertEqual(delayed["phase"], "delayed")
        for k in ("result", "evidence", "contrast", "attempts", "solution", "params"):
            self.assertNotIn(k, delayed)
        self.conn.execute("INSERT OR REPLACE INTO plans VALUES(?,?,?,?)", (db.USER_ID, "x", "{}", w["due"]))
        done = self.submit(delayed, self.next_value(delayed))
        self.assertEqual(done["phase"], "done")
        self.assertEqual(dx.queue(self.conn), [])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0], 0)
        after = db.mastery_map(self.conn)
        self.assertEqual([kp for kp in after if before[kp] != after[kp]], ["cs_ds_array"])
        self.assertGreater(after["cs_ds_array"]["p_mastery"], before["cs_ds_array"]["p_mastery"])
        self.assertEqual(after["cs_ds_array"]["reps"], before["cs_ds_array"]["reps"])
        with self.assertRaises(dx.Stale):
            self.submit(delayed, "123")

    def test_failure_remediation_and_daily_limit(self):
        two = [self.submit(self.start(), "4000") for _ in range(2)]
        reserved = [self.submit(r, self.next_value(r)) for r in two]
        self.now.return_value = reserved[0]["due"]
        old = db.mastery_map(self.conn)
        retry = self.submit(reserved[0], "-99")
        self.assertEqual(retry["phase"], "practice")
        new = db.mastery_map(self.conn)
        self.assertLess(new["cs_ds_array"]["p_mastery"], old["cs_ds_array"]["p_mastery"])
        done = self.submit(reserved[1], self.next_value(reserved[1]))
        self.assertIsNone(done["attempts"][-1]["update"])
        self.assertEqual(db.mastery_map(self.conn), new)
        pending = self.submit(retry, self.next_value(retry))
        self.assertEqual(pending["due"], "2026-01-03 13:30:00")
        self.now.return_value = pending["due"]
        self.assertEqual(self.submit(pending, self.next_value(pending))["phase"], "done")
        s = dx.stats(self.conn)
        self.assertEqual((s["delayed"], s["delayed_ok"]), (2, 1))
        rep = report.weekly(self.conn, KnowledgeGraph.load(self.conn))
        self.assertEqual(s, rep["diagnostics"])
        self.assertIn("延时复测首答正确 1 轮，共 2 轮", report.to_markdown(rep))

    def test_all_topics_new_tasks_and_correct_branch(self):
        for key, f in FAMILIES.items():
            with self.subTest(key=key):
                r = self.start(key, str(f.predict(f.default)[0]))
                for _ in range(2):
                    x = dx._load(self.conn, r["id"])[1]["next"]
                    r = self.submit(r, str(f.predict(x)[0]))
                    if r["phase"] != "probe":
                        break
                self.assertEqual(r["phase"], "transfer")
                self.assertEqual(r["result"]["code"], "clear")
                t = self.submit(r, "-999999")
                self.assertEqual(t["phase"], "practice")
                self.assertEqual(self.submit(t, self.next_value(t))["phase"], "waiting")
        s = dx.stats(self.conn)
        self.assertEqual((s["transfer"], s["transfer_ok"]), (8, 0))

    def test_validate_inputs_before_recording(self):
        base = {"topic": "array", "params": [1000, 1, 4], "qid": "Q139", "answer": "4000"}
        for fields in (
            {"topic": "other"},
            {"params": [2, 0, 4]},
            {"params": [1000, True, 4]},
            {"params": [1000, 2, 4]},
            {"qid": "Q001"},
            {"answer": "1/0"},
        ):
            with self.assertRaises(Invalid):
                dx.start(self.conn, {**base, **fields})
        self.assertEqual(dx.stats(self.conn)["runs"], 0)


if __name__ == "__main__":
    unittest.main()
