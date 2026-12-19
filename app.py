import os
import re
import threading
import webbrowser
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Literal

import uvicorn
from fastapi import FastAPI, Form, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

import assist
import bank
import engine
from storage import add_item, add_node, database, graph, init, observe, one

main = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
lan = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
main.add_middleware(
    TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
)


@main.middleware("http")
async def local_only(req, call_next):
    origin = req.headers.get("origin")
    if origin and origin not in ("http://127.0.0.1:8787", "http://localhost:8787"):
        return JSONResponse({"detail": "只允许本机页面访问"}, 403)
    return await call_next(req)


@main.exception_handler(ValueError)
async def invalid(req, err):
    return JSONResponse({"detail": str(err)}, 400)


Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)
]


class Input(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    sub: Name


class Config(Input):
    quota: int = Field(ge=1, le=12)
    focus: Literal["先修补漏", "临期巩固"]
    prompt: str = Field(default="", max_length=400)
    online: bool = False


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=5000)
    answer: str = Field(default="", max_length=3000)
    topic: str = Field(default="", max_length=50)


class Batch(Input):
    kind: Literal["例题", "错题"]
    items: list[Question] = Field(min_length=1, max_length=40)


class Plan(Input):
    offset: Literal[0, 1] = 0


class Grade(BaseModel):
    id: int
    grade: Literal[0, 1, 2, 3]


class Answer(BaseModel):
    id: int
    answer: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=3000)
    ]


class Chain(Input):
    path: list[Name] = Field(min_length=1, max_length=8)
    keys: str = Field(default="", max_length=200)


def config(c, s):
    return one(c, "SELECT * FROM subject WHERE sub=?", s)


@main.get("/api/subjects")
def subjects():
    with database() as c:
        return [r[0] for r in c.execute("SELECT sub FROM subject ORDER BY rowid")]


@main.post("/api/subject")
def subject(data: Input):
    with database() as c:
        if not c.execute(
            "INSERT OR IGNORE INTO subject(sub) VALUES(?)", (data.sub,)
        ).rowcount:
            raise ValueError("科目已存在")
    return data.sub


@main.post("/api/chain")
def chain(data: Chain):
    with database() as c:
        config(c, data.sub)
        g = graph(c, data.sub)
        for i, k in enumerate(data.path):
            prev = data.path[i - 1] if i else None
            if k in g:
                if prev and prev not in g[k]["parents"]:
                    raise ValueError("已有节点只能作为起点或沿已有边延伸，请检查顺序")
                continue
            add_node(
                c,
                data.sub,
                k,
                {prev: 0.9} if prev else {},
                k + " " + (data.keys if i == len(data.path) - 1 else ""),
            )
            g[k] = {"parents": {}}
    return data.path


@main.get("/api/report")
def report(sub: Name):
    with database() as c:
        cfg = config(c, sub)
        g = graph(c, sub)
        history = [
            dict(r)
            for r in c.execute(
                "SELECT e.*,i.text FROM event e JOIN item i ON i.id=e.item WHERE e.sub=? AND action='复习' ORDER BY e.rowid DESC LIMIT 30",
                (sub,),
            )
        ]
        return {
            "config": cfg,
            "nodes": [
                {key: node[key] for key in ("name", "stage", "p", "parents", "errors")}
                for node in g.values()
            ],
            "history": history,
            "model": bool(os.getenv("MODEL_NAME")),
            "today": date.today().isoformat(),
        }


@main.post("/api/config")
def settings(data: Config):
    with database() as c:
        prior = config(c, data.sub)
        if prior["prompt"] != data.prompt or prior["online"] != data.online:
            c.execute(
                "UPDATE item SET mode='历史变式' WHERE sub=? AND kind='练习' AND mode='按知识点出题' AND id NOT IN (SELECT item FROM event)",
                (data.sub,),
            )
        c.execute(
            "UPDATE subject SET quota=?,focus=?,prompt=?,online=? WHERE sub=?",
            (data.quota, data.focus, data.prompt, data.online, data.sub),
        )
        c.execute(
            "DELETE FROM task WHERE sub=? AND day>=?",
            (data.sub, date.today().isoformat()),
        )
        return config(c, data.sub)


@main.get("/api/items")
def items(sub: Name):
    with database() as c:
        return [
            dict(r)
            for r in c.execute(
                "SELECT * FROM item WHERE sub=? ORDER BY id DESC", (sub,)
            )
        ]


@main.get("/api/trace/{qid}")
def detail(qid: int):
    with database() as c:
        q = one(c, "SELECT * FROM item WHERE id=?", qid)
        g = graph(c, q["sub"])
        return dict(
            item=q,
            retrieval=engine.retrieve(q["text"], g),
            **engine.trace(q["topic"], g),
        )


@main.post("/api/answer")
def answer(data: Answer):
    with database() as c:
        item = one(c, "SELECT * FROM item WHERE id=?", data.id)
        c.execute(
            "UPDATE item SET answer=?,source='手动核对' WHERE id=?",
            (data.answer, data.id),
        )
        c.execute(
            "UPDATE node SET question=?, answer=? WHERE sub=? AND name=? AND (question='' OR question=?) AND stage='自建'",
            (item["text"], data.answer, item["sub"], item["topic"], item["text"]),
        )
        c.execute(
            "DELETE FROM task WHERE sub=? AND day>=?",
            (item["sub"], date.today().isoformat()),
        )
        return one(c, "SELECT * FROM item WHERE id=?", data.id)


def classify(q, g, kind, cfg):
    candidates = engine.retrieve(q.text, g)
    top = candidates[0] if candidates else None
    key = q.topic or (top and top["name"])
    if not g:
        raise ValueError("请先在知识图谱建立该科知识点")
    if not key or key not in g:
        raise ValueError("没有匹配到该科知识点，请在预览中手动选择")
    conf = 1.0 if q.topic else top["confidence"]
    local = assist.local_answer(q.text, g)
    ans = q.answer or local
    source = (
        "手动提供"
        if q.answer and q.answer != local
        else "本地匹配"
        if ans
        else "待补答案"
    )
    mode = "指定知识点" if q.topic else "规则解析"
    level = (
        "进阶"
        if len(q.text) > 110 or "(2)" in engine.norm(q.text)
        else "中等"
        if g[key]["parents"]
        else "基础"
    )
    cause = (
        "计算步骤"
        if re.search("计算|求导|积分|解方程", q.text)
        else "概念辨析"
        if "定义" in q.text
        else "方法选择"
    )
    if cfg["online"] and os.getenv("MODEL_NAME"):
        result = assist.parse(cfg, q.text, [r["name"] for r in candidates])
        if result:
            mode = "模型解析"
            cause, level = result.cause, result.level
            if not ans:
                ans, source = result.answer, "模型补全 · 需核对"
    return {
        "text": q.text,
        "answer": ans,
        "topic": key,
        "confidence": conf,
        "cause": cause if kind == "错题" else "无",
        "level": level,
        "source": source,
        "mode": mode,
        "kind": kind,
    }


@main.post("/api/questions")
def save(data: Batch):
    with database() as c:
        cfg = config(c, data.sub)
        g = graph(c, data.sub)
        parsed = []
        for q in data.items:
            row = classify(q, g, data.kind, cfg)
            if not row["answer"]:
                old = c.execute(
                    """SELECT answer FROM item WHERE sub=? AND topic=? AND text=?
                     AND answer!='' AND source IN ('手动核对','手动提供')
                     ORDER BY id DESC LIMIT 1""",
                    (data.sub, row["topic"], row["text"]),
                ).fetchone()
                if old:
                    row["answer"], row["source"] = old[0], "已核对原题"
            parsed.append(row)
            if row["mode"] != "模型解析":
                cfg["online"] = False  # 首次调用失败，本批其余题直接走本地
        result = []
        for row in parsed:
            node = g[row["topic"]]
            if row["answer"] and not node["question"]:
                c.execute(
                    "UPDATE node SET question=?,answer=? WHERE sub=? AND name=? AND question=?",
                    (row["text"], row["answer"], data.sub, row["topic"], ""),
                )
            result.append(add_item(c, data.sub, **row))
        c.execute(
            "DELETE FROM task WHERE sub=? AND day>=?",
            (data.sub, date.today().isoformat()),
        )
        return result


def supplement(c, cfg, node, day):
    sub, k = cfg["sub"], node["name"]
    used = {
        r[0]
        for r in c.execute(
            "SELECT text FROM item WHERE sub=? AND topic=? AND mode!='历史变式'",
            (sub, k),
        )
    }
    url = ""
    online = assist.exercise(cfg, node) if cfg["online"] else None
    if not online:
        cfg["online"] = False  # 同一计划内失败后不重复等待网络
    if online and online[0] not in used:
        text, ans, source, url = online
    elif node["template"]:
        n = 3
        while True:
            text, ans = bank.variant(node, n)
            if text not in used:
                break
            n += 1
        source = "本地变式"
    elif node["question"] and node["answer"]:
        # 自建学科没有数学模板，使用该科目已核对内容做回忆题。
        parts = re.findall(r"[a-zA-Z0-9.]+|[\u4e00-\u9fff]{1,4}", node["answer"])
        for word in dict.fromkeys(parts):
            text = (
                "根据原题补全答案："
                + node["question"]
                + "\n"
                + node["answer"].replace(word, "____", 1)
            )
            if text not in used:
                ans = word + "（完整答案：" + node["answer"] + "）"
                source = "本题填空"
                break
        else:
            return None
    else:
        return None
    return add_item(
        c, sub, text, ans, k, "练习", 1, "无", "基础", source, "按知识点出题", url, day
    )


@main.post("/api/plan")
def plan(data: Plan):
    day = date.today() + timedelta(days=data.offset)
    ds, sub = day.isoformat(), data.sub
    with database() as c:
        c.execute("BEGIN IMMEDIATE")
        cfg = config(c, sub)
        g = graph(c, sub)
        done = [
            dict(r)
            for r in c.execute(
                "SELECT i.*,e.grade FROM event e JOIN item i ON e.item=i.id WHERE e.day=? AND e.sub=? AND action='复习'",
                (ds, sub),
            )
        ]
        quota = max(0, cfg["quota"] - len(done))
        pool = [
            dict(r)
            for r in c.execute(
                """SELECT * FROM item WHERE sub=? AND due<=? AND answer!='' AND mode!='历史变式'
              AND id NOT IN (SELECT item FROM event WHERE day=? AND action='复习')""",
                (sub, ds, ds),
            )
        ]
        pool.sort(
            key=lambda q: (engine.priority(q, g, day, cfg["focus"]), q["id"]),
            reverse=True,
        )
        chosen = []

        def take(q, reason):
            if q and len(chosen) < quota and q["id"] not in [r["id"] for r in chosen]:
                chosen.append(dict(q, reason=reason))

        for r in c.execute(
            "SELECT i.*,t.reason FROM task t JOIN item i ON i.id=t.item WHERE t.day=? AND t.sub=? AND i.due<=? ORDER BY t.rowid",
            (ds, sub, ds),
        ):
            take(dict(r), r["reason"])
        wrong = [q for q in pool if q["kind"] == "错题"]
        for q in wrong:
            take(q, "错题重做")
        topics = []
        for q in wrong:
            path = engine.trace(q["topic"], g)["chain"]
            topics.append(path[0] if cfg["focus"] == "先修补漏" else q["topic"])
        topics += sorted(g, key=lambda k: g[k]["p"])
        for k in dict.fromkeys(topics):
            if len(chosen) >= quota:
                break
            if any(q["topic"] == k for q in chosen):
                continue
            ready = next(
                (q for q in pool if q["topic"] == k and q["kind"] == "练习"), None
            )
            q = ready or supplement(c, cfg, g[k], ds)
            take(
                q,
                "先修补漏"
                if any(k in engine.trace(w["topic"], g)["chain"][:-1] for w in wrong)
                else "薄弱点练习",
            )
        for q in pool:
            take(q, "到期巩固")
        while len(chosen) < quota and topics:
            q = supplement(c, cfg, g[topics[0]], ds)
            if not q:
                break
            take(q, "同类练习")
        c.execute("DELETE FROM task WHERE sub=? AND day=?", (sub, ds))
        for q in chosen:
            c.execute(
                "INSERT INTO task VALUES(?,?,?,?)", (ds, sub, q["id"], q["reason"])
            )
            q["chain"] = engine.trace(q["topic"], g)["chain"]
            q["mastery"] = g[q["topic"]]["p"]
            seen = c.execute(
                "SELECT 1 FROM event WHERE item=? AND action='复习'", (q["id"],)
            ).fetchone()
            q["recall"] = engine.retention(q, day) if seen else None
        return {"day": ds, "tasks": chosen, "done": done, "quota": cfg["quota"]}


@main.post("/api/grade")
def grade(data: Grade):
    today = date.today()
    with database() as c:
        c.execute("BEGIN IMMEDIATE")
        item = one(c, "SELECT * FROM item WHERE id=?", data.id)
        if not item["answer"] or item["due"] > today.isoformat():
            raise ValueError("该题未到期或缺答案，请刷新计划")
        if data.grade == 0:
            c.execute(
                "UPDATE item SET kind='错题',cause='复习遗忘' WHERE id=?", (data.id,)
            )
        p = observe(c, item, data.grade, "复习")
        s, due = engine.schedule(item, data.grade, today, p)
        c.execute(
            "UPDATE item SET last=?,stability=?,due=? WHERE id=?",
            (today.isoformat(), s, due, data.id),
        )
        c.execute(
            "DELETE FROM task WHERE sub=? AND day>?", (item["sub"], today.isoformat())
        )
        return {"mastery": p, "stability": s, "due": due}


@main.post("/api/import")
def upload(sub: Annotated[Name, Form()], file: UploadFile):
    from imports import extract

    with database() as c:
        config(c, sub)
    try:
        text, mode = extract(file.filename or "", file.file.read(12 * 1024 * 1024 + 1))
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("读取失败，请检查格式或转为图片，也可以直接粘贴题干") from exc
    if not text.strip():
        raise ValueError("未识别到正文，请裁剪、换清晰图片或手动粘贴")
    return {"text": text, "mode": mode}


class Preview(Input):
    text: str = Field(max_length=100000, min_length=1)


@main.post("/api/preview")
def preview(data: Preview):
    with database() as c:
        config(c, data.sub)
        g = graph(c, data.sub)
        rows = engine.split_questions(data.text)
        if not 1 <= len(rows) <= 40:
            raise ValueError("请每批录入 1 到 40 道题")
        for r in rows:
            r["candidates"] = engine.retrieve(r["text"], g)
            r["answer"] = r["answer"] or assist.local_answer(r["text"], g)
        return rows


@main.get("/api/suggest")
def suggest(sub: Name):
    from collections import Counter

    with database() as c:
        g = graph(c, sub)
        groups = Counter()
        for r in c.execute(
            "SELECT text,topic FROM item WHERE sub=? AND kind!='练习'", (sub,)
        ):
            for term in re.findall(
                r"【([^】]{2,16})】|(?:求解|解释|计算|说明|分析)([一-龥]{2,10})",
                r["text"],
            ):
                key = next(filter(bool, term)).split("的")[0]
                if key and key not in g:
                    groups[r["topic"], key] += 1
        return [
            {"path": k + " → " + t, "count": n} for (k, t), n in groups.most_common(8)
        ]


# 局域网进程没有任何读取数据库或调用付费模型的路由。
class RequestPrompt(Input):
    topic: Name
    prompt: str = Field(default="", max_length=400)


class Proposal(BaseModel):
    topic: Name
    mastery: float = Field(ge=0, le=1)
    recall: float = Field(ge=0, le=1)


class RemotePlan(Input):
    topics: list[Proposal] = Field(min_length=1, max_length=30)
    quota: int = Field(ge=1, le=12)
    prompt: str = Field(default="", max_length=400)


@lan.post("/prompt")
def build_prompt(data: RequestPrompt):
    return {
        "prompt": assist.prompt(data.sub, data.topic, data.prompt),
        "schema": assist.Exercise.model_json_schema(),
    }


@lan.post("/plan")
def remote_plan(data: RemotePlan):
    order = sorted(data.topics, key=lambda t: 0.6 * t.mastery + 0.4 * t.recall)
    return [
        {"topic": t.topic, "prompt": assist.prompt(data.sub, t.topic, data.prompt)}
        for t in order[: data.quota]
    ]


main.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True))

if __name__ == "__main__":
    init()
    threading.Thread(
        target=uvicorn.run,
        args=(lan,),
        kwargs={"host": "0.0.0.0", "port": 8788},
        daemon=True,
    ).start()
    if os.getenv("TRACE_BROWSER") == "1":
        threading.Timer(1.6, lambda: webbrowser.open("http://127.0.0.1:8787")).start()
    uvicorn.run(main, host="127.0.0.1", port=8787)
