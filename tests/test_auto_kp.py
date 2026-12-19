"""新课程/新题型在无候选时自动补充知识点的隔离测试。"""

from __future__ import annotations

import os
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from cuoti.core import db, understand, webkb
from cuoti.core.kg import KnowledgeGraph


class _EmptyIndex:
    vector_backend = "test"

    def search_kps(self, text, top_k=12, subject=""):
        return []


class AutoKpTest(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, CUOTI_SEED_HISTORY="0", LLM_API_KEY="")
        env.start()
        self.addCleanup(env.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "auto.db"
        db.init_db(self.path)
        self.conn = db.get_conn(self.path)
        self.addCleanup(self.conn.close)
        self.kg = KnowledgeGraph.load(self.conn)

    def test_offline_auto_supplement_new_subject(self):
        with patch("cuoti.core.llm.status", return_value={"enabled": False}):
            nodes = webkb.auto_supplement(
                self.conn,
                self.kg,
                "分布式系统",
                "说明 CAP 定理中一致性与可用性的取舍。",
            )
            self.conn.commit()
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0]["subject"], "分布式系统")
        self.assertTrue(nodes[0]["auto_created"])
        self.assertIn("CAP", nodes[0]["name"])
        kg = KnowledgeGraph.load(self.conn)
        self.assertTrue(kg.has(nodes[0]["id"]))
        self.assertEqual(kg.node(nodes[0]["id"])["chapter"], "自动补充")

    def test_llm_auto_supplement_and_dedupe(self):
        answer = {
            "nodes": [
                {
                    "name": "CAP定理",
                    "chapter": "分布式一致性",
                    "description": "一致性、可用性与分区容错三者取舍",
                    "aliases": ["CAP"],
                    "prerequisites": [],
                }
            ]
        }
        with (
            patch("cuoti.core.llm.status", return_value={"enabled": True}),
            patch("cuoti.core.llm.chat_json", return_value=answer),
        ):
            first = webkb.auto_supplement(
                self.conn, self.kg, "分布式系统", "CAP定理说明"
            )
            self.conn.commit()
            kg = KnowledgeGraph.load(self.conn)
            second = webkb.auto_supplement(
                self.conn, kg, "分布式系统", "CAP定理说明"
            )
        self.assertEqual(first[0]["name"], "CAP定理")
        self.assertTrue(first[0]["auto_created"])
        self.assertEqual(second[0]["id"], first[0]["id"])
        self.assertFalse(second[0]["auto_created"])
        rows = self.conn.execute(
            "SELECT COUNT(*) FROM knowledge_points WHERE subject='分布式系统'"
        ).fetchone()[0]
        self.assertEqual(rows, 1)

    def test_understand_new_subject_without_manual_kp(self):
        with patch("cuoti.core.llm.status", return_value={"enabled": False}):
            result = understand.understand(
                self.conn,
                self.kg,
                _EmptyIndex(),
                "在分布式系统中，说明 CAP 定理中一致性与可用性的取舍。",
                subject_hint="分布式系统",
            )
        self.assertTrue(result["auto_supplemented"])
        self.assertEqual(result["knowledge_points"][0]["subject"], "分布式系统")
        self.assertTrue(result["auto_created_points"])
        self.assertNotIn("请填写", result.get("engine_note", ""))


if __name__ == "__main__":
    unittest.main()
