"""纯开发自查，隔离数据库，未使用真实学生记录。"""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import app
import assist
import engine
import storage

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


class Flow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db = patch.object(storage, "DB", Path(tmp.name) / "check.sqlite3")
        db.start()
        self.addCleanup(db.stop)
        storage.init()
        self.c = TestClient(app.main)

    def post(self, route, **data):
        data.setdefault("sub", "数学")
        if route in ("answer", "grade"):
            data.pop("sub")
        res = self.c.post("/api/" + route, json=data)
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def report(self, s="数学"):
        return self.c.get("/api/report", params={"sub": s}).json()

    def put(self, text, kind="错题", subject="数学", **extra):
        return self.post(
            "questions", sub=subject, kind=kind, items=[dict(text=text, **extra)]
        )[0]

    def test_seed_and_reopen(self):
        storage.init()
        g = self.report()["nodes"] + self.report("物理")["nodes"]
        self.assertEqual(len(g), 36)
        self.assertEqual(sum(len(x["parents"]) for x in g), 39)
        self.assertEqual(sum(x["stage"] == "大学" for x in g), 21)
        for sub in ("数学", "物理"):
            self.assertTrue(
                all(
                    q["answer"]
                    for q in self.c.get("/api/items", params={"sub": sub}).json()
                )
            )

    def test_subject_scope_and_suggestions(self):
        self.post("subject", sub="网络")
        self.assertEqual(self.post("plan", sub="网络")["tasks"], [])
        self.post("chain", sub="网络", path=["分层", "传输层"], keys="TCP")
        q = self.put(
            "解释【拥塞控制】在 TCP 的作用。",
            subject="网络",
            topic="传输层",
            answer="避免负载过高",
        )
        result = self.c.get("/api/trace/" + str(q["id"])).json()
        self.assertEqual(result["chain"], ["分层", "传输层"])
        self.assertTrue(
            all(a["name"] in ("分层", "传输层") for a in result["retrieval"])
        )
        self.assertIn(
            "拥塞控制", self.c.get("/api/suggest", params={"sub": "网络"}).text
        )
        self.assertTrue(
            all(a["sub"] == "网络" for a in self.post("plan", sub="网络")["tasks"])
        )
        self.assertEqual(
            self.c.post(
                "/api/chain", json={"sub": "网络", "path": ["传输层", "分层"]}
            ).status_code,
            400,
        )

    def test_example_error_and_trace(self):
        name = "幂函数求导"

        def mastery():
            return next(g["p"] for g in self.report()["nodes"] if g["name"] == name)

        p = mastery()
        self.put("求 y=7x² 的导数。", "例题")
        self.assertEqual(mastery(), p)
        self.put("求 y=8x² 的导数。")
        self.assertLess(mastery(), p)
        q = self.put("求 y=(3x+1)² 的导数。")
        self.assertIn("6(3x+1)", q["answer"])
        r = self.c.get("/api/trace/" + str(q["id"])).json()
        self.assertEqual(r["chain"], [name, "复合函数求导"])
        self.assertTrue(
            r["retrieval"][0]["bm25"] > 0 and r["retrieval"][0]["cosine"] > 0
        )
        self.assertGreater(r["candidates"][0]["score"], 0)
        self.assertTrue(
            any(a["depth"] >= 2 and a["strength"] < 1 for a in r["candidates"])
        )

    def test_review_report_due(self):
        p = self.post("plan")
        self.assertEqual(p, self.post("plan"))
        self.assertTrue(all(t["answer"] and t["text"] for t in p["tasks"]))
        self.assertEqual([t["kind"] for t in p["tasks"]], ["错题"] * 3 + ["练习"] * 2)
        q = p["tasks"][0]
        r = self.post("grade", id=q["id"], grade=3)
        self.assertGreater(r["mastery"], q["mastery"])
        self.assertGreater(r["stability"], 1)
        self.assertGreater(r["due"], p["day"])
        self.assertEqual(len(self.post("plan")["tasks"]), 4)
        self.assertEqual(self.report()["history"][0]["item"], q["id"])
        self.assertEqual(
            self.c.post("/api/grade", json={"id": q["id"], "grade": 2}).status_code, 400
        )
        other = p["tasks"][-1]
        forgotten = self.post("grade", id=other["id"], grade=0)
        self.assertLess(forgotten["stability"], r["stability"])
        tomorrow = self.post("plan", offset=1)
        self.assertEqual(forgotten["due"], tomorrow["day"])
        self.assertIn(
            other["id"], [i["id"] for i in tomorrow["tasks"] if i["kind"] == "错题"]
        )
        self.post("config", quota=3, focus="临期巩固", prompt="练习计算")
        self.assertEqual(len(self.post("plan")["tasks"]), 1)
        self.assertEqual(len(self.post("plan", offset=1)["tasks"]), 3)
        self.assertEqual(self.report()["config"]["prompt"], "练习计算")

    def test_pending_and_correction(self):
        q = self.put("求这个未知函数的三阶导数。", topic="幂函数求导")
        self.assertFalse(q["answer"])
        self.assertNotIn(q["id"], [i["id"] for i in self.post("plan")["tasks"]])
        self.post("answer", id=q["id"], answer="条件不足，需要给出函数。")
        self.assertIn(q["id"], [i["id"] for i in self.post("plan")["tasks"]])

    def test_document_split(self):
        for f in SAMPLES.iterdir():
            if "答辩" in f.name:
                continue
            if f.suffix not in (".txt", ".md", ".docx", ".pdf") or "扫描" in f.name:
                continue
            math = f.suffix in (".md", ".docx")
            sub = "数学" if math else "物理"
            text = self.c.post(
                "/api/import",
                data={"sub": sub},
                files={"file": (f.name, f.read_bytes())},
            ).json()["text"]
            data = self.post("preview", sub=sub, text=text)
            self.assertEqual(len(data), 3 if math else 2)
            if math:
                self.assertIn("(2)", data[-1]["text"])
                self.assertTrue(data[-1]["answer"])
            else:
                self.assertEqual(data[1]["candidates"][0]["name"], "转动定律")
        a = engine.split_questions("第 1 题 3.14 是什么？\n（1）甲\n(2)乙\n第2题 丙")
        self.assertEqual(len(a), 2)

    def test_real_ocr(self):
        for filename in ("物理识别.png", "扫描页.pdf"):
            res = self.c.post(
                "/api/import",
                data={"sub": "物理"},
                files={"file": (filename, (SAMPLES / filename).read_bytes())},
            )
            self.assertEqual(res.status_code, 200, res.text)
            text = res.json()["text"]
            self.assertIn("加速度", text)
            q = self.put(text, subject="物理")
            self.assertEqual(q["topic"], "牛顿第二定律")
            self.assertIn("5", q["answer"])

    def test_bad_files(self):
        for name in ("broken.pdf", "a.jpg", "b.docx", "c.txt"):
            data = b"broken" if name != "c.txt" else b""
            r = self.c.post(
                "/api/import", data={"sub": "数学"}, files={"file": (name, data)}
            )
            self.assertEqual(r.status_code, 400)
        self.assertEqual(self.put("解方程 3x+2=11。")["answer"], "x=3")

    def test_port_boundary(self):
        c = TestClient(app.lan)
        self.assertEqual(
            c.post("/prompt", json={"sub": "数学", "topic": "特征值"}).status_code, 200
        )
        self.assertEqual(
            c.post(
                "/plan",
                json={
                    "sub": "数学",
                    "quota": 1,
                    "topics": [{"topic": "极限", "mastery": 0.4, "recall": 0.7}],
                },
            ).status_code,
            200,
        )
        self.assertEqual({r.path for r in app.lan.routes}, {"/prompt", "/plan"})
        for url in (
            "/",
            "/docs",
            "/api/items",
            "/api/reset",
            "/api/plan",
            "/openapi.json",
        ):
            self.assertEqual(c.get(url).status_code, 404)
        self.assertEqual(
            self.c.get(
                "/api/subjects", headers={"Origin": "https://example.org"}
            ).status_code,
            403,
        )

    @patch.dict(os.environ, MODEL_NAME="test")
    def test_offline_invalid_model(self):
        self.post("config", quota=5, online=True, focus="先修补漏")
        with (
            patch("assist.httpx.post", side_effect=httpx.ConnectError("offline")),
            patch("assist.httpx.get", side_effect=httpx.ConnectError("offline")),
        ):
            q = self.put("求 y=(4x+1)² 的导数。")
            self.assertEqual(q["mode"], "规则解析")
            self.assertTrue(self.post("plan")["tasks"][-1]["answer"])
        with patch(
            "assist.httpx.post",
            return_value=self.response(
                {"choices": [{"message": {"content": '{"answer":" "}'}}]}
            ),
        ):
            self.assertIsNone(assist.ask(assist.Exercise, {}))

    def response(self, data):
        return httpx.Response(
            200, json=data, request=httpx.Request("GET", "https://example.org")
        )

    @patch.dict(os.environ, MODEL_NAME="test")
    def test_reference_model_fixture(self):
        ref = "https://math.stackexchange.com/questions/123"
        fake = self.response(
            {
                "items": [
                    {
                        "title": "chain rule practice",
                        "link": ref,
                        "accepted_answer_id": 1,
                    }
                ]
            }
        )
        response = self.response(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"text": "求 (4x+1)² 的导数", "answer": "8(4x+1)"}
                            )
                        }
                    }
                ]
            }
        )
        with (
            patch("assist.httpx.get", return_value=fake),
            patch("assist.httpx.post", return_value=response) as req,
        ):
            result = assist.exercise(
                {"sub": "数学", "prompt": "写明步骤"},
                {"name": "复合函数求导", "term": "chain rule"},
            )
            self.assertEqual(result[3], ref)
            self.assertIn(
                "写明步骤", req.call_args.kwargs["json"]["messages"][1]["content"]
            )

    def test_intervals_and_prerequisite_threshold(self):
        from datetime import date

        today = date(2025, 5, 1)
        q = {"last": "2025-04-27", "stability": 4}
        self.assertAlmostEqual(engine.retention(q, today), 0.9)
        _, weak = engine.schedule(q, 2, today, 0.3)
        _, strong = engine.schedule(q, 2, today, 0.95)
        _, easy = engine.schedule(q, 3, today, 0.95)
        self.assertLess(weak, strong)
        self.assertLess(strong, easy)
        with storage.database() as c:
            g = storage.graph(c, "数学")
            for node in g.values():
                node["p"] = 0.85
            self.assertEqual(engine.trace("复合函数求导", g)["chain"], ["复合函数求导"])

    def test_reuse_answer_only_in_subject(self):
        text = "已知特征值，如何判断矩阵可逆？"
        self.put(text, "例题", answer="所有特征值都非零")
        self.assertEqual(self.put(text)["answer"], "所有特征值都非零")
        self.assertEqual(self.put(text, subject="物理", topic="密度")["answer"], "")


if __name__ == "__main__":
    unittest.main()
