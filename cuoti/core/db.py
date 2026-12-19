# -*- coding: utf-8 -*-
"""SQLite 数据层：建表、播种、常用读写。"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from . import seed_kg
from .config import DB_PATH, FSRS_DECAY, FSRS_FACTOR, REVIEW_TARGET
from .embed import pack, vectorize

SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS users(
  id TEXT PRIMARY KEY, name TEXT, grade TEXT, created_at TEXT);

CREATE TABLE IF NOT EXISTS knowledge_points(
  id TEXT PRIMARY KEY, name TEXT, subject TEXT, stage TEXT, chapter TEXT,
  aliases TEXT, description TEXT, embedding BLOB);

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

CREATE INDEX IF NOT EXISTS idx_q_created ON questions(created_at);
CREATE INDEX IF NOT EXISTS idx_q_kp ON questions(kp_primary);
CREATE INDEX IF NOT EXISTS idx_rv_ts ON reviews(ts);
CREATE INDEX IF NOT EXISTS idx_rv_kp ON reviews(kp_id);
"""

USER_ID = "u1"
USER_NAME = "刘同学"


def get_conn(db_path: Path | str | None = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path or DB_PATH), timeout=15, check_same_thread=False)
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
def init_db(db_path: Path | str | None = None, reset: bool = False) -> None:
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    if reset and path.exists():
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(path) + suffix)
            if p.exists():
                p.unlink()
    conn = get_conn(path)
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(questions)")}
    if "question_type" not in cols:
        conn.execute("ALTER TABLE questions ADD COLUMN question_type TEXT DEFAULT '错题'")
    conn.commit()
    _seed(conn)
    conn.close()


def _seed(conn: sqlite3.Connection) -> None:
    cur = conn.execute("SELECT COUNT(*) AS n FROM knowledge_points")
    if cur.fetchone()["n"] > 0:
        return

    now = datetime.now()
    # 用户
    conn.execute(
        "INSERT OR REPLACE INTO users(id,name,grade,created_at) VALUES(?,?,?,?)",
        (USER_ID, USER_NAME, "初三", now_str()),
    )

    # 知识点
    for nid, name, subject, stage, chapter, aliases, desc in seed_kg.NODES:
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
        conn.execute("INSERT OR REPLACE INTO kp_edges(src,dst,weight) VALUES(?,?,?)", (src, dst, w))

    # 初始掌握度：只给未复习先验，不写入任何历史复习记录
    q_kp = {q[5] for q in seed_kg.QUESTIONS}
    for nid, *_rest in seed_kg.NODES:
        prior = seed_kg.MASTERY_SEED.get(nid)
        p0 = prior[0] if prior else (0.55 if nid in q_kp else 0.66)
        # 初始难度取种子先验；稳定性不使用种子的历史值，避免把“未复习”
        # 伪装成已经复习过（首次评分后也不会出现 6 天→3.7 天）。
        d0 = prior[2] if prior and len(prior) > 2 else 4.8
        conn.execute(
            "INSERT OR REPLACE INTO mastery(user_id,kp_id,p_mastery,stability,difficulty,"
            "last_review,next_review,reps,lapses) VALUES(?,?,?,?,?,?,?,?,?)",
            (USER_ID, nid, p0, 1.0, float(d0), None, None, 0, 0),
        )

    # 种子错题
    for qid, subject, stem, formula, answer, kp, etype, ecause, diff, days_ago in seed_kg.QUESTIONS:
        plain, formulas = _stem_parts(stem)
        emb = vectorize(stem)
        created = (now - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            "INSERT INTO questions(id,subject,stem,plain,formulas,answer,analysis,image_path,"
            "ocr_engine,ocr_confidence,kp_primary,kp_tags,error_type,error_cause,difficulty,"
            "source,engine,created_at,embedding) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (qid, subject, stem, plain, json.dumps([formula] if formula else formulas, ensure_ascii=False),
             answer, "", "", "seed", 1.0, kp, json.dumps([kp], ensure_ascii=False),
             etype, ecause, diff, "seed", "seed", created, pack(emb)),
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
    return q


def list_questions(conn: sqlite3.Connection, limit: int = 100, subject: str | None = None,
                   kp: str | None = None) -> list[dict]:
    sql = "SELECT id,subject,stem,answer,kp_primary,kp_tags,error_type,error_cause,difficulty," \
          "question_type,created_at,ocr_engine,ocr_confidence FROM questions"
    where, args = [], []
    if subject:
        where.append("subject=?")
        args.append(subject)
    if kp:
        where.append("(kp_primary=? OR kp_tags LIKE ?)")
        args.extend([kp, f'%"{kp}"%'])
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY datetime(created_at) DESC LIMIT ?"
    args.append(limit)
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
    return dicts(conn.execute("SELECT id,name,subject,stage,chapter,aliases,description,embedding"
                              " FROM knowledge_points"))


def record_review(conn: sqlite3.Connection, question_id: str | None, kp_id: str,
                  grade: int, r_before: float, stability_after: float,
                  interval: float, source: str = "manual", user_id: str = USER_ID) -> None:
    correct = 1 if grade >= 2 else 0
    conn.execute(
        "INSERT INTO reviews(user_id,question_id,kp_id,ts,grade,correct,r_before,"
        "stability_after,interval_days,source) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (user_id, question_id, kp_id, now_str(), grade, correct, round(r_before, 3),
         round(stability_after, 2), round(interval, 1), source),
    )
    conn.commit()


def set_mastery(conn: sqlite3.Connection, kp_id: str, p: float, stability: float,
                difficulty: float, next_review: datetime, reps: int, lapses: int,
                user_id: str = USER_ID) -> None:
    conn.execute(
        "INSERT INTO mastery(user_id,kp_id,p_mastery,stability,difficulty,last_review,next_review,"
        "reps,lapses) VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id,kp_id) DO UPDATE SET "
        "p_mastery=excluded.p_mastery, stability=excluded.stability, difficulty=excluded.difficulty,"
        " last_review=excluded.last_review, next_review=excluded.next_review,"
        " reps=excluded.reps, lapses=excluded.lapses",
        (user_id, kp_id, round(p, 4), round(stability, 3), round(difficulty, 3),
         now_str(), next_review.strftime("%Y-%m-%d %H:%M:%S"), reps, lapses),
    )








DEFAULT_PREFERENCES = {
    "study_prompt": "",
    "plan_per_subject": 4,
    "focus": "均衡",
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
    return out


def save_preferences(conn: sqlite3.Connection, prefs: dict) -> dict:
    current = get_preferences(conn)
    study_prompt = str(prefs.get("study_prompt") or "")[:600]
    try:
        per = max(1, min(12, int(prefs.get("plan_per_subject", current["plan_per_subject"]))))
    except (TypeError, ValueError):
        per = current["plan_per_subject"]
    focus = str(prefs.get("focus") or current["focus"])[:20]
    for key, value in (("study_prompt", study_prompt),
                       ("plan_per_subject", str(per)),
                       ("focus", focus)):
        conn.execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (key, value))
    conn.commit()
    return {"study_prompt": study_prompt, "plan_per_subject": per, "focus": focus}
