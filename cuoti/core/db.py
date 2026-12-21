# -*- coding: utf-8 -*-
"""SQLite 数据层：建表、播种、常用读写。"""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from .. import access
from . import seed_kg
from .config import DB_PATH, FSRS_DECAY, FSRS_FACTOR, PREREQ_GATE, REVIEW_TARGET
from .embed import pack, vectorize

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS seen(subject TEXT, fingerprint TEXT, qid TEXT, PRIMARY KEY(subject,fingerprint));
CREATE TABLE IF NOT EXISTS finished(day TEXT,qid TEXT,subject TEXT,payload TEXT,PRIMARY KEY(day,qid));
CREATE TABLE IF NOT EXISTS evidence(id INTEGER PRIMARY KEY, kp TEXT, ts TEXT, p REAL, s REAL, days REAL, correct INTEGER);
CREATE TABLE IF NOT EXISTS qterms(subject TEXT, term TEXT, qid TEXT, freq INTEGER, PRIMARY KEY(subject,term,qid)) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS idx_qterms_term ON qterms(term);
CREATE TABLE IF NOT EXISTS generated(subject TEXT, fingerprint TEXT, stem TEXT, PRIMARY KEY(subject,fingerprint));
CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY, subject TEXT, payload TEXT, ts TEXT);


CREATE TABLE IF NOT EXISTS diagnostic_runs(
  id TEXT PRIMARY KEY, topic TEXT NOT NULL, qid TEXT, phase TEXT NOT NULL,
  due TEXT, created TEXT NOT NULL, updated TEXT NOT NULL, payload TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_diagnostic_due ON diagnostic_runs(phase,due);
CREATE TABLE IF NOT EXISTS diagnostic_observations(
  kp_id TEXT, day TEXT, run_id TEXT, correct INTEGER, PRIMARY KEY(kp_id,day));
CREATE TABLE IF NOT EXISTS llm_families(
  id TEXT PRIMARY KEY, subject TEXT NOT NULL, name TEXT NOT NULL, spec TEXT NOT NULL,
  created TEXT NOT NULL, updated TEXT, enabled INTEGER NOT NULL DEFAULT 1,
  version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS llm_rubrics(
  id TEXT PRIMARY KEY, subject TEXT NOT NULL, name TEXT NOT NULL, spec TEXT NOT NULL,
  created TEXT NOT NULL, updated TEXT, enabled INTEGER NOT NULL DEFAULT 1,
  version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS llm_family_versions(
  id TEXT NOT NULL, version INTEGER NOT NULL, spec TEXT NOT NULL, created TEXT NOT NULL,
  PRIMARY KEY(id, version));
CREATE TABLE IF NOT EXISTS llm_rubric_versions(
  id TEXT NOT NULL, version INTEGER NOT NULL, spec TEXT NOT NULL, created TEXT NOT NULL,
  PRIMARY KEY(id, version));
CREATE TABLE IF NOT EXISTS rubric_runs(
  id TEXT PRIMARY KEY, topic TEXT NOT NULL, phase TEXT NOT NULL, created TEXT NOT NULL,
  updated TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS llm_cache(
  cache_key TEXT PRIMARY KEY, payload TEXT NOT NULL, created TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, name TEXT, grade TEXT, created_at TEXT);

CREATE TABLE IF NOT EXISTS knowledge_points(
  id TEXT PRIMARY KEY, name TEXT, subject TEXT, stage TEXT, chapter TEXT,
  aliases TEXT, description TEXT, embedding BLOB,
  course_generated INTEGER NOT NULL DEFAULT 0);

CREATE TABLE IF NOT EXISTS kp_edges(
  src TEXT NOT NULL, dst TEXT NOT NULL, weight REAL DEFAULT 0.8,
  PRIMARY KEY(src, dst));

CREATE TABLE IF NOT EXISTS questions(
  id TEXT PRIMARY KEY, subject TEXT, stem TEXT, plain TEXT, formulas TEXT,
  answer TEXT, analysis TEXT, image_path TEXT, ocr_engine TEXT, ocr_confidence REAL,
  kp_primary TEXT, kp_tags TEXT, error_type TEXT, error_cause TEXT,
  difficulty REAL, source TEXT, question_type TEXT DEFAULT '错题', engine TEXT, created_at TEXT, embedding BLOB);

CREATE TABLE IF NOT EXISTS mastery(
  user_id TEXT NOT NULL, kp_id TEXT NOT NULL,
  p_mastery REAL DEFAULT 0.5, stability REAL DEFAULT 1.0, difficulty REAL DEFAULT 5.0,
  last_review TEXT, next_review TEXT, reps INTEGER DEFAULT 0, lapses INTEGER DEFAULT 0,
  PRIMARY KEY(user_id, kp_id));

CREATE TABLE IF NOT EXISTS reviews(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, question_id TEXT, kp_id TEXT,
  ts TEXT, grade INTEGER, correct INTEGER, r_before REAL, stability_after REAL,
  interval_days REAL, source TEXT);

CREATE TABLE IF NOT EXISTS traces(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, question_id TEXT,
  target_kp TEXT, root_cause TEXT, chain TEXT, confidence REAL,
  engine TEXT, created_at TEXT);

CREATE TABLE IF NOT EXISTS reports(
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT, week TEXT,
  payload TEXT, created_at TEXT);

CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT);

CREATE TABLE IF NOT EXISTS plans(
  user_id TEXT NOT NULL, date TEXT NOT NULL, payload TEXT NOT NULL,
  created_at TEXT, PRIMARY KEY(user_id, date));

CREATE INDEX IF NOT EXISTS idx_qsub ON questions(subject,kp_primary,difficulty);
CREATE INDEX IF NOT EXISTS idx_q_created ON questions(created_at);
CREATE INDEX IF NOT EXISTS idx_q_kp ON questions(kp_primary);
CREATE INDEX IF NOT EXISTS idx_rv_ts ON reviews(ts);
CREATE INDEX IF NOT EXISTS idx_rv_kp ON reviews(kp_id);
"""

USER_ID = "u1"
USER_NAME = "刘同学"


def db_file():
    return access.directory(DB_PATH.parent) / DB_PATH.name


def get_conn(db_path: Path | str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path or db_file()), timeout=8)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def dt(s: str | None) -> datetime:
    if not s:
        return datetime.now()
    try:
        return datetime.strptime(s[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return datetime.now()


def days_between(a: str | None, b: str | None) -> float:
    return (dt(b) - dt(a)).total_seconds() / 86400.0


def retrievability(elapsed_days: float, stability: float) -> float:
    """FSRS-4.5 记忆保留率 R(t,S) = (1 + FACTOR*t/S)^DECAY。"""
    s = max(stability, 0.1)
    t = max(elapsed_days, 0.0)
    return (1.0 + FSRS_FACTOR * t / s) ** FSRS_DECAY


def interval_for(stability: float, target: float = REVIEW_TARGET) -> float:
    """给定目标保留率反解复习间隔（天）。"""
    s = max(stability, 0.1)
    return max(1.0, min(180.0, s / FSRS_FACTOR * (target ** (1.0 / FSRS_DECAY) - 1.0)))


# ---------------------------------------------------------------- 初始化
def init_db(db_path: Path | str | None = None, reset: bool = False, *, with_demo: bool = False) -> None:
    path = Path(db_path or db_file())
    path.parent.mkdir(parents=True, exist_ok=True)
    if reset and path.exists():
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(path) + suffix)
            if p.exists():
                p.unlink()
    conn = get_conn(path)
    from .study import SCHEMA as study_schema

    from .courses import SCHEMA as course_schema
    conn.executescript(SCHEMA + study_schema + course_schema)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(questions)")}
    if "question_type" not in cols:
        conn.execute("ALTER TABLE questions ADD COLUMN question_type TEXT DEFAULT '错题'")
    topic_cols = {r[1] for r in conn.execute("PRAGMA table_info(course_topics)")}
    if "owned" not in topic_cols:
        conn.execute("ALTER TABLE course_topics ADD COLUMN owned INTEGER NOT NULL DEFAULT 0")
    if "evidence" not in topic_cols:
        conn.execute("ALTER TABLE course_topics ADD COLUMN evidence TEXT NOT NULL DEFAULT ''")
    if "confidence" not in topic_cols:
        conn.execute("ALTER TABLE course_topics ADD COLUMN confidence REAL")
    if "verified" not in topic_cols:
        conn.execute("ALTER TABLE course_topics ADD COLUMN verified INTEGER NOT NULL DEFAULT 1")
    if "pending_reason" not in topic_cols:
        conn.execute("ALTER TABLE course_topics ADD COLUMN pending_reason TEXT NOT NULL DEFAULT ''")
    kp_cols = {r[1] for r in conn.execute("PRAGMA table_info(knowledge_points)")}
    if "course_generated" not in kp_cols:
        conn.execute("ALTER TABLE knowledge_points ADD COLUMN course_generated INTEGER NOT NULL DEFAULT 0")
    conn.execute(
        "UPDATE knowledge_points SET course_generated=1 WHERE id IN "
        "(SELECT kp_id FROM course_topics WHERE owned=1 AND kp_id IS NOT NULL)"
    )
    for table in ("llm_families", "llm_rubrics"):
        fields = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if "updated" not in fields:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN updated TEXT")
        if "enabled" not in fields:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN enabled INTEGER NOT NULL DEFAULT 1")
        if "version" not in fields:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN version INTEGER NOT NULL DEFAULT 1")
        conn.execute(f"UPDATE {table} SET updated=created WHERE updated IS NULL")
    conn.execute(
        "INSERT OR IGNORE INTO llm_family_versions(id, version, spec, created) "
        "SELECT id, version, spec, COALESCE(updated, created) FROM llm_families"
    )
    conn.execute(
        "INSERT OR IGNORE INTO llm_rubric_versions(id, version, spec, created) "
        "SELECT id, version, spec, COALESCE(updated, created) FROM llm_rubrics"
    )
    conn.commit()
    _seed(conn)
    _split_408_courses(conn)
    _retire_high_school_samples(conn)
    _remove_high_school_kps(conn)
    from .quality import index_question

    if not conn.execute("SELECT 1 FROM settings WHERE k='index_v2'").fetchone():
        for row in conn.execute("SELECT id,subject,stem FROM questions"):
            index_question(conn, *row)
        conn.execute("INSERT INTO settings VALUES('index_v2','1')")
        conn.execute("DELETE FROM plans")
        conn.commit()
    try:
        if with_demo:
            from .courses import install_demo
            with conn:
                install_demo(conn)
    finally:
        conn.close()


def _retire_high_school_samples(conn):
    """删除所有关联高中知识点的题目及其学习记录；高中知识点随后一并清理。"""
    high = {row[0] for row in conn.execute("SELECT id FROM knowledge_points WHERE stage='高中'")}
    if not high:
        return
    question_ids = []
    for row in conn.execute("SELECT id,kp_primary,kp_tags FROM questions"):
        try:
            tags = json.loads(row["kp_tags"] or "[]")
        except (TypeError, json.JSONDecodeError):
            tags = []
        if row["kp_primary"] in high or any(tag in high for tag in tags if isinstance(tag, str)):
            question_ids.append(row["id"])
    if not question_ids:
        return
    with conn:
        for table, column in (
            ("qterms", "qid"), ("seen", "qid"), ("finished", "qid"),
            ("study_notes", "qid"), ("paper_items", "qid"), ("diagnostic_runs", "qid"),
            ("reviews", "question_id"), ("traces", "question_id"),
        ):
            conn.executemany(f"DELETE FROM {table} WHERE {column}=?",
                             [(qid,) for qid in question_ids])
        conn.executemany("DELETE FROM questions WHERE id=?", [(qid,) for qid in question_ids])
        conn.execute("DELETE FROM plans")


def _remove_high_school_kps(conn: sqlite3.Connection) -> None:
    """彻底移除高中知识点及其图谱、掌握度、笔记和诊断引用。"""
    high = {row[0] for row in conn.execute("SELECT id FROM knowledge_points WHERE stage='高中'")}
    if not high:
        return
    with conn:
        for kid in high:
            conn.execute("DELETE FROM kp_edges WHERE src=? OR dst=?", (kid, kid))
            conn.execute("DELETE FROM mastery WHERE kp_id=?", (kid,))
            conn.execute("DELETE FROM evidence WHERE kp=?", (kid,))
            conn.execute("DELETE FROM diagnostic_observations WHERE kp_id=?", (kid,))
            conn.execute("DELETE FROM study_notes WHERE kp=?", (kid,))
            conn.execute("DELETE FROM reviews WHERE kp_id=?", (kid,))
            conn.execute("DELETE FROM course_topics WHERE kp_id=?", (kid,))
            conn.execute(
                "DELETE FROM traces WHERE target_kp=? OR root_cause=? OR chain LIKE ?",
                (kid, kid, f'%"{kid}"%'),
            )
        conn.executemany("DELETE FROM knowledge_points WHERE id=?", [(kid,) for kid in high])
        conn.execute("DELETE FROM plans")


def _split_408_courses(conn: sqlite3.Connection) -> None:
    """把旧库单科「计算机408」迁成四门独立学科（幂等）。

    先修边 ID 不变；KnowledgeGraph 会自动忽略跨学科边，因此原有
    3 条组织原理→操作系统的跨科边不再进入某门课的先修图。
    """
    mapping = (
        ("cs_ds_", "数据结构"),
        ("cs_co_", "计算机组成原理"),
        ("cs_os_", "操作系统"),
        ("cs_cn_", "计算机网络"),
    )
    changed = False
    for prefix, subject in mapping:
        cur = conn.execute(
            "UPDATE knowledge_points SET subject=? WHERE subject='计算机408' AND id LIKE ?",
            (subject, prefix + "%"),
        )
        changed = changed or cur.rowcount > 0
        cur = conn.execute(
            "UPDATE questions SET subject=? WHERE subject='计算机408' AND kp_primary LIKE ?",
            (subject, prefix + "%"),
        )
        changed = changed or cur.rowcount > 0
    if changed:
        # 索引表按科目存键，随主数据一起迁移；无法映射的旧缓存直接丢弃。
        conn.execute(
            "UPDATE qterms SET subject=(SELECT subject FROM questions q WHERE q.id=qterms.qid) "
            "WHERE subject='计算机408' AND EXISTS(SELECT 1 FROM questions q WHERE q.id=qterms.qid)"
        )
        conn.execute(
            "UPDATE seen SET subject=(SELECT subject FROM questions q WHERE q.id=seen.qid) "
            "WHERE subject='计算机408' AND EXISTS(SELECT 1 FROM questions q WHERE q.id=seen.qid)"
        )
        conn.execute(
            "UPDATE finished SET subject=(SELECT subject FROM questions q WHERE q.id=finished.qid) "
            "WHERE subject='计算机408' AND EXISTS(SELECT 1 FROM questions q WHERE q.id=finished.qid)"
        )
        conn.execute("DELETE FROM generated WHERE subject='计算机408'")
        conn.execute("DELETE FROM proposals WHERE subject='计算机408'")
        conn.execute("DELETE FROM plans")
        conn.commit()


def _seed(conn: sqlite3.Connection) -> None:
    cur = conn.execute("SELECT COUNT(*) AS n FROM knowledge_points")
    if cur.fetchone()["n"] > 0:
        return

    now = datetime.now()
    # 用户
    conn.execute(
        "INSERT OR REPLACE INTO users(id,name,grade,created_at) VALUES(?,?,?,?)",
        (USER_ID, USER_NAME, "大学", now_str()),
    )

    # 高中知识点不再进入新档案；旧档案由 _remove_high_school_kps 清理。
    high = {nid for nid, _name, _subject, stage, *_rest in seed_kg.NODES if stage == "高中"}

    # 知识点
    for nid, name, subject, stage, chapter, aliases, desc in seed_kg.NODES:
        if nid in high:
            continue
        extra = seed_kg.ALIAS_EXTRA.get(nid, [])
        alias_text = " ".join(dict.fromkeys(list(aliases) + extra))
        emb = vectorize(f"{name} {alias_text} {desc}")
        conn.execute(
            "INSERT INTO knowledge_points(id,name,subject,stage,chapter,aliases,description,embedding)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (nid, name, subject, stage, chapter, alias_text, desc, pack(emb)),
        )

    # 依赖边
    for src, dst, w in seed_kg.EDGES:
        if src in high or dst in high:
            continue
        conn.execute("INSERT OR REPLACE INTO kp_edges(src,dst,weight) VALUES(?,?,?)", (src, dst, w))

    # 初始掌握度：只给未复习先验，不写入任何历史复习记录
    q_kp = {q[5] for q in seed_kg.QUESTIONS}
    for nid, *_rest in seed_kg.NODES:
        if nid in high:
            continue
        prior = seed_kg.MASTERY_SEED.get(nid)
        p0 = prior[0] if prior else (0.55 if nid in q_kp else 0.66)
        stability, difficulty, last, due, reps, lapses = 1.0, 4.8, None, None, 0, 0
        if prior and os.getenv("CUOTI_SEED_HISTORY") == "1":
            _, stability, difficulty, days, reps, lapses = prior
            if days is not None:
                moment = now - timedelta(days=days)
                last = moment.strftime("%Y-%m-%d %H:%M:%S")
                due = (moment + timedelta(days=interval_for(stability))).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "INSERT OR REPLACE INTO mastery(user_id,kp_id,p_mastery,stability,difficulty,"
            "last_review,next_review,reps,lapses) VALUES(?,?,?,?,?,?,?,?,?)",
            (USER_ID, nid, p0, stability, difficulty, last, due, reps, lapses),
        )

    conn.execute(
        "INSERT OR REPLACE INTO settings VALUES('seed_mode',?)",
        ("history" if os.getenv("CUOTI_SEED_HISTORY") == "1" else "prior",),
    )
    # 种子错题
    for qid, subject, stem, formula, answer, kp, etype, ecause, diff, days_ago in seed_kg.QUESTIONS:
        if kp in high:
            continue
        plain, formulas = _stem_parts(stem)
        emb = vectorize(stem)
        created = (now - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "INSERT INTO questions(id,subject,stem,plain,formulas,answer,analysis,image_path,"
            "ocr_engine,ocr_confidence,kp_primary,kp_tags,error_type,error_cause,difficulty,"
            "source,engine,created_at,embedding) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                qid,
                subject,
                stem,
                plain,
                json.dumps([formula] if formula else formulas, ensure_ascii=False),
                answer,
                "",
                "",
                "seed",
                1.0,
                kp,
                json.dumps([kp], ensure_ascii=False),
                etype,
                ecause,
                diff,
                "seed",
                "seed",
                created,
                pack(emb),
            ),
        )
    conn.commit()


def _stem_parts(stem: str) -> tuple[str, list[str]]:
    from .text import split_stem

    return split_stem(stem)


# ---------------------------------------------------------------- 查询辅助
def dicts(rows) -> list[dict]:
    return [dict(r) for r in rows]


def get_question(conn: sqlite3.Connection, qid: str) -> dict | None:
    row = conn.execute("SELECT * FROM questions WHERE id=?", (qid,)).fetchone()
    if not row:
        return None
    q = dict(row)
    for key in ("formulas", "kp_tags"):
        try:
            q[key] = json.loads(q.get(key) or "[]")
        except json.JSONDecodeError:
            q[key] = []
    q.pop("embedding", None)
    from .courses import metadata
    q["paper_item"] = metadata(conn, qid)
    return q


def count_questions(
    conn: sqlite3.Connection,
    subject: str | None = None,
    kp: str | None = None,
    question_id: str | None = None,
) -> int:
    where, args = [], []
    if question_id:
        where.append("id=?")
        args.append(question_id)
    if subject:
        where.append("subject=?")
        args.append(subject)
    if kp:
        where.append("(kp_primary=? OR kp_tags LIKE ?)")
        args.extend([kp, f'%"{kp}"%'])
    sql = "SELECT COUNT(*) FROM questions"
    if where:
        sql += " WHERE " + " AND ".join(where)
    return int(conn.execute(sql, args).fetchone()[0])


def list_questions(
    conn: sqlite3.Connection,
    limit: int = 100,
    subject: str | None = None,
    kp: str | None = None,
    offset: int = 0,
    question_id: str | None = None,
) -> list[dict]:
    sql = (
        "SELECT id,subject,stem,answer,kp_primary,kp_tags,error_type,error_cause,difficulty,"
        "question_type,created_at,ocr_engine,ocr_confidence FROM questions"
    )
    where, args = [], []
    if question_id:
        where.append("id=?")
        args.append(question_id)
    if subject:
        where.append("subject=?")
        args.append(subject)
    if kp:
        where.append("(kp_primary=? OR kp_tags LIKE ?)")
        args.extend([kp, f'%"{kp}"%'])
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?"
    args.extend([limit, offset])
    out = []
    for r in conn.execute(sql, args):
        d = dict(r)
        try:
            d["kp_tags"] = json.loads(d.get("kp_tags") or "[]")
        except json.JSONDecodeError:
            d["kp_tags"] = []
        out.append(d)
    return out


def mastery_map(conn: sqlite3.Connection, user_id: str = USER_ID) -> dict[str, dict]:
    out = {}
    for r in conn.execute("SELECT * FROM mastery WHERE user_id=?", (user_id,)):
        out[r["kp_id"]] = dict(r)
    return out


def get_kp(conn: sqlite3.Connection, kp_id: str) -> dict | None:
    r = conn.execute("SELECT * FROM knowledge_points WHERE id=?", (kp_id,)).fetchone()
    return dict(r) if r else None


def all_kps(conn: sqlite3.Connection) -> list[dict]:
    return dicts(
        conn.execute(
            """SELECT id,name,subject,stage,chapter,aliases,description,embedding FROM knowledge_points k
               WHERE stage IS NOT '高中'
                  OR EXISTS (SELECT 1 FROM questions q WHERE q.kp_primary=k.id OR instr(q.kp_tags, '"'||k.id||'"')>0)
                  OR EXISTS (SELECT 1 FROM study_notes n WHERE n.kp=k.id)"""
        )
    )


def record_review(
    conn: sqlite3.Connection,
    question_id: str | None,
    kp_id: str,
    grade: int,
    r_before: float,
    stability_after: float,
    interval: float,
    source: str = "manual",
    user_id: str = USER_ID,
) -> None:
    correct = 1 if grade >= 2 else 0
    conn.execute(
        "INSERT INTO reviews(user_id,question_id,kp_id,ts,grade,correct,r_before,"
        "stability_after,interval_days,source) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            user_id,
            question_id,
            kp_id,
            now_str(),
            grade,
            correct,
            round(r_before, 3),
            round(stability_after, 2),
            round(interval, 1),
            source,
        ),
    )


def set_mastery(
    conn: sqlite3.Connection,
    kp_id: str,
    p: float,
    stability: float,
    difficulty: float,
    next_review: datetime,
    reps: int,
    lapses: int,
    user_id: str = USER_ID,
) -> None:
    conn.execute(
        "INSERT INTO mastery(user_id,kp_id,p_mastery,stability,difficulty,last_review,next_review,"
        "reps,lapses) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id,kp_id) DO UPDATE SET "
        "p_mastery=excluded.p_mastery, stability=excluded.stability, difficulty=excluded.difficulty,"
        " last_review=excluded.last_review, next_review=excluded.next_review,"
        " reps=excluded.reps, lapses=excluded.lapses",
        (
            user_id,
            kp_id,
            round(p, 4),
            round(stability, 3),
            round(difficulty, 3),
            now_str(),
            next_review.strftime("%Y-%m-%d %H:%M:%S"),
            reps,
            lapses,
        ),
    )


DEFAULT_PREFERENCES = {
    "study_prompt": "",
    "plan_per_subject": 4,
    "focus": "均衡",
    "retention": REVIEW_TARGET,
    "gate": PREREQ_GATE,
}


def get_preferences(conn: sqlite3.Connection) -> dict:
    out = dict(DEFAULT_PREFERENCES)
    for row in conn.execute("SELECT k,v FROM settings"):
        if row["k"] in out:
            out[row["k"]] = row["v"]
    try:
        out["plan_per_subject"] = max(1, min(12, int(out["plan_per_subject"])))
    except (TypeError, ValueError):
        out["plan_per_subject"] = 4
    out["study_prompt"] = str(out.get("study_prompt") or "")[:600]
    out["focus"] = str(out.get("focus") or "均衡")[:20]
    for key in ("gate", "retention"):
        out[key] = float(out[key])
    return out


def save_preferences(conn: sqlite3.Connection, prefs: dict) -> dict:
    current = get_preferences(conn)
    current.update({k: v for k, v in prefs.items() if k in current})
    current["plan_per_subject"] = int(current["plan_per_subject"])
    current["retention"] = float(current["retention"])
    current["gate"] = float(current["gate"])
    if (
        not 1 <= current["plan_per_subject"] <= 12
        or not 0.8 <= current["retention"] <= 0.97
        or not 0.4 <= current["gate"] <= 0.9
        or current["focus"] not in ("均衡", "基础巩固", "提高", "考试冲刺")
        or not isinstance(current["study_prompt"], str)
        or len(current["study_prompt"]) > 600
    ):
        raise ValueError("偏好参数超出范围")
    with conn:
        conn.executemany("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", current.items())
        from .personal import parameters

        scale = parameters(conn)["scale"]
        # 重新排期时沿用上次复习时间，已完成任务由日志恢复。
        for row in conn.execute("SELECT * FROM mastery WHERE last_review IS NOT NULL"):
            due = dt(row["last_review"]) + timedelta(
                days=interval_for(row["stability"] * scale, current["retention"])
            )
            conn.execute(
                "UPDATE mastery SET next_review=? WHERE user_id=? AND kp_id=?",
                (due.strftime("%Y-%m-%d %H:%M:%S"), row["user_id"], row["kp_id"]),
            )
        conn.execute("DELETE FROM plans")
    return current
