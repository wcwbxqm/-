import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import bank
from engine import bkt

DB = Path(os.environ.get("TRACE_DB", Path(__file__).with_name("study.sqlite3")))


@contextmanager
def database():
    con = sqlite3.connect(DB, timeout=45)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def one(c, sql, *args):
    row = c.execute(sql, args).fetchone()
    if not row:
        raise ValueError("没有找到对应记录")
    return dict(row)


def graph(c, sub):
    data = {}
    after = (date.today() - timedelta(days=6)).isoformat()
    for row in c.execute(
        """SELECT *, (SELECT count(*) FROM event e WHERE e.sub=n.sub AND
            e.topic=n.name AND e.day>=? AND e.grade=0) errors FROM node n WHERE sub=? ORDER BY rowid""",
        (after, sub),
    ):
        g = dict(row)
        g["parents"] = json.loads(g["parents"])
        data[g["name"]] = g
    return data


def add_node(
    c,
    sub,
    name,
    parents,
    keys,
    question="",
    answer="",
    stage="自建",
    template="",
    solution="",
    term="",
):
    c.execute(
        "INSERT INTO node VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (
            sub,
            name,
            json.dumps(parents),
            keys,
            question,
            answer,
            stage,
            template,
            solution,
            term,
            0.55,
        ),
    )


def observe(c, item, grade, action):
    sub, k = item["sub"], item["topic"]
    p = one(c, "SELECT p FROM node WHERE sub=? AND name=?", sub, k)["p"]
    new = bkt(p, grade > 0)
    c.execute("UPDATE node SET p=? WHERE sub=? AND name=?", (new, sub, k))
    c.execute(
        "INSERT INTO event VALUES(?,?,?,?,?,?,?,?)",
        (date.today().isoformat(), sub, k, item["id"], grade, action, p, new),
    )
    return new


def add_item(
    c,
    sub,
    text,
    answer,
    topic,
    kind,
    confidence,
    cause,
    level,
    source,
    mode="规则解析",
    url="",
    due=None,
):
    now = date.today().isoformat()
    cur = c.execute(
        """INSERT INTO item(sub,text,answer,topic,kind,confidence,cause,level,source,mode,url,last,due,stability)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            sub,
            text,
            answer,
            topic,
            kind,
            confidence,
            cause,
            level,
            source,
            mode,
            url,
            now,
            due or now,
            1.0,
        ),
    )
    item = one(c, "SELECT * FROM item WHERE id=?", cur.lastrowid)
    if kind == "错题":
        observe(c, item, 0, "录入")
    return item


def init():
    with database() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS subject(sub TEXT PRIMARY KEY,quota INTEGER DEFAULT 5,
            focus TEXT DEFAULT '先修补漏',prompt TEXT DEFAULT '',online INTEGER DEFAULT 0);
        CREATE TABLE IF NOT EXISTS node(sub TEXT REFERENCES subject,name TEXT,parents TEXT,keys TEXT,
            question TEXT,answer TEXT,stage TEXT,template TEXT,solution TEXT,term TEXT,p REAL,PRIMARY KEY(sub,name));
        CREATE TABLE IF NOT EXISTS item(id INTEGER PRIMARY KEY,sub TEXT,text TEXT,answer TEXT,topic TEXT,
            kind TEXT,confidence REAL,cause TEXT,level TEXT,source TEXT,mode TEXT,url TEXT,last TEXT,due TEXT,
            stability REAL,FOREIGN KEY(sub,topic) REFERENCES node(sub,name));
        CREATE TABLE IF NOT EXISTS event(day TEXT,sub TEXT,topic TEXT,item INTEGER REFERENCES item,
            grade INTEGER,action TEXT,before REAL,after REAL);
        CREATE UNIQUE INDEX IF NOT EXISTS once_per_day ON event(day,item) WHERE action='复习';
        CREATE TABLE IF NOT EXISTS task(day TEXT,sub TEXT,item INTEGER REFERENCES item,reason TEXT,
            PRIMARY KEY(day,sub,item));
        """)
        if c.execute("SELECT count(*) FROM subject").fetchone()[0]:
            return
        for sub in bank.DATA:
            c.execute("INSERT INTO subject(sub) VALUES(?)", (sub,))
            for node in bank.rows(sub):
                add_node(c, sub, **node)
                wrong = node["name"] in bank.WRONG
                add_item(
                    c,
                    sub,
                    node["question"],
                    node["answer"],
                    node["name"],
                    "错题" if wrong else "例题",
                    1,
                    "方法选择" if wrong else "无",
                    "中等" if node["stage"] == "大学" else "基础",
                    "自编样题",
                    "人工标注",
                )
