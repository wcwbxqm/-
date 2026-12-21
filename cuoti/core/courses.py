"""按个人档案导入课程题、整卷作答与逐问自评。"""
from collections import Counter
import json
from pathlib import Path

from . import quality, study
from .db import USER_ID, get_question, now_str
from .embed import pack, vectorize
from .text import split_stem
from .webkb import insert_node

SCHEMA = """
CREATE TABLE IF NOT EXISTS paper_items(
    qid TEXT PRIMARY KEY REFERENCES questions(id), subject TEXT NOT NULL, paper TEXT NOT NULL,
    number INTEGER NOT NULL, detail TEXT NOT NULL, UNIQUE(subject,paper,number));
CREATE TABLE IF NOT EXISTS paper_results(
    id INTEGER PRIMARY KEY, subject TEXT NOT NULL, paper TEXT NOT NULL, created TEXT NOT NULL,
    score INTEGER NOT NULL, total INTEGER NOT NULL, seconds INTEGER NOT NULL, responses TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS paper_drafts(
    subject TEXT NOT NULL, paper TEXT NOT NULL, updated TEXT NOT NULL,
    seconds INTEGER NOT NULL, answers TEXT NOT NULL, PRIMARY KEY(subject,paper));
CREATE INDEX IF NOT EXISTS idx_review_item ON reviews(user_id,question_id,id);
"""


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("请检查题号、用时及各问分值")
    return value


def encode(data):
    return json.dumps(data, ensure_ascii=False)


DEMO_FILE = Path(__file__).resolve().parents[1] / "resources" / "distributed_computing_2026.json"


def install_demo(conn):
    """将两份作业一次性录入当前档案，和其他个人题目使用同一套存储。"""
    key = "distributed_computing_2026_v1"
    if conn.execute("SELECT 1 FROM settings WHERE k=?", (key,)).fetchone():
        return
    body = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    # 同名试卷若已有不同题目，整套示例另用卷名，不覆盖用户原卷。
    existing = {}
    for paper, number, stem in conn.execute(
        """SELECT i.paper,i.number,q.stem FROM paper_items i JOIN questions q ON q.id=i.qid
           WHERE i.subject=?""", (body["subject"],)
    ):
        existing.setdefault(paper, {})[number] = stem
    for paper in {q["paper"] for q in body["questions"]} & existing.keys():
        items = [q for q in body["questions"] if q["paper"] == paper]
        expected = {q["number"]: (q.get("context", "") + "\n\n" + q["stem"]).strip() for q in items}
        if any(expected.get(n) != stem for n, stem in existing[paper].items()):
            name = paper + "（示例）"
            index = 2
            while name in existing:
                name = f"{paper}（示例 {index}）"
                index += 1
            for item in items:
                item["paper"] = name
    import_course(conn, body, demo=True)
    conn.execute("INSERT INTO settings(k,v) VALUES(?, '1')", (key,))


def import_course(conn, body, *, demo=False):
    """按卷名和原题号去重。在调用者事务内执行，任何冲突均不覆盖旧答案。"""
    checked = study.checked
    sub = checked(body.get("subject"), 40, True)
    items = body.get("questions")
    if (body.get("format") != "course-v1" or not isinstance(items, list)
            or not 1 <= len(items) <= 300):
        raise ValueError("请选择 course-v1 课程文件，每次最多 300 道题")
    inserted = 0
    keys = set()
    current = conn.execute("SELECT MAX(CAST(substr(id,2) AS INTEGER)) FROM questions WHERE id GLOB 'Q[0-9]*'").fetchone()[0] or 0
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("请检查题目格式")
        paper = checked(item.get("paper"), 80, True)
        num = integer(item.get("number"), 1, 9999)
        if (paper, num) in keys:
            raise ValueError("文件中出现重复的卷名和题号")
        keys.add((paper, num))
        topic = checked(item.get("topic"), 64, True)
        context = checked(item.get("context", ""), 5000)
        prompt = checked(item.get("stem"), 6000, True)
        stem = (context + "\n\n" + prompt).strip()
        answer = checked(item.get("answer"), 8000, True)
        analysis = checked(item.get("analysis", ""), 3000)
        points = item.get("points")
        if not isinstance(points, list) or not 1 <= len(points) <= 30:
            raise ValueError("每道题需提供各问分值")
        detail = dict(title=checked(item.get("title"), 100, True), kind=checked(item.get("kind", "综合题"), 30),
                      source=checked(item.get("source", ""), 200), page=integer(item.get("page", 1), 1, 9999),
                      points=[integer(p, 1, 1000) for p in points], context=context, prompt=prompt,
                      paper=paper, number=num)
        if item.get("diagram"):
            if not isinstance(item["diagram"], dict):
                raise ValueError("执行图格式有误")
            detail["diagram"] = {k: checked(item["diagram"].get(k), 16, True)
                                 for k in ("sender", "receiver", "send", "receive", "after")}
        old = conn.execute("""SELECT q.stem FROM paper_items i JOIN questions q ON q.id=i.qid
                            WHERE i.subject=? AND i.paper=? AND i.number=?""", (sub, paper, num)).fetchone()
        if old:
            if old[0] != stem:
                raise ValueError(f"{paper} 第 {num} 题与已有题目冲突。请核对卷名和题号")
            continue
        match = quality.exact(conn, sub, stem)
        if match and not demo:
            raise ValueError(f"{paper} 第 {num} 题已有相同题干，请先核对")
        if match and demo:
            # 单独录入过的原题沿用原编号、作答和笔记，仅补足缺失内容及卷内位置。
            qid = match["id"]
            reused = conn.execute("""UPDATE questions SET
                answer=CASE WHEN trim(coalesce(answer,''))='' THEN ? ELSE answer END,
                analysis=CASE WHEN trim(coalesce(analysis,''))='' THEN ? ELSE analysis END
                WHERE id=? AND source='user' AND stem=?
                  AND NOT EXISTS(SELECT 1 FROM paper_items WHERE qid=?)""",
                (answer, analysis, qid, stem, qid))
            if reused.rowcount:
                conn.execute("INSERT INTO paper_items VALUES(?,?,?,?,?)", (qid, sub, paper, num, encode(detail)))
                inserted += 1
                continue
        kid = insert_node(conn, sub, topic, paper, detail["title"], [detail["title"], detail["kind"]])
        current += 1
        qid = f"Q{current:03d}"
        plain, formulas = split_stem(stem)
        difficulty = min(.95, .25 + sum(points) / 40)
        conn.execute("""INSERT INTO questions
            (id,subject,stem,plain,formulas,answer,analysis,image_path,ocr_engine,ocr_confidence,
             kp_primary,kp_tags,error_type,error_cause,difficulty,source,question_type,engine,created_at,embedding)
            VALUES(?,?,?,?,?,?,?,'','manual',1,?,?,'','',?,'user','普通题','course',?,?)""",
                     (qid, sub, stem, plain, encode(formulas), answer, analysis, kid, encode([kid]),
                      difficulty, now_str(), pack(vectorize(stem))))
        quality.index_question(conn, qid, sub, stem)
        conn.execute("INSERT INTO paper_items VALUES(?,?,?,?,?)", (qid, sub, paper, num, encode(detail)))
        inserted += 1
    if inserted:
        study.clear_plan(conn, sub)
        conn.execute("DELETE FROM plans WHERE user_id=? AND date=?", (USER_ID, now_str()[:10]))
    return {"subject": sub, "added": inserted, "existing": len(items) - inserted}


def metadata(conn, qid):
    row = conn.execute("SELECT detail FROM paper_items WHERE qid=?", (qid,)).fetchone()
    return json.loads(row[0]) if row else None


def counts(conn):
    return [dict(r) for r in conn.execute("""
        SELECT q.subject,COUNT(*) total,COUNT(r.id) practiced,
               SUM(CASE WHEN r.grade>=3 THEN 1 ELSE 0 END) passed,
               SUM(CASE WHEN trim(COALESCE(q.answer,''))='' THEN 1 ELSE 0 END) missing
        FROM questions q LEFT JOIN reviews r ON r.id=(
            SELECT MAX(x.id) FROM reviews x WHERE x.user_id=? AND x.question_id=q.id)
        WHERE q.source='user' OR EXISTS (SELECT 1 FROM study_notes n WHERE n.qid=q.id)
        GROUP BY q.subject ORDER BY total DESC,q.subject""", (USER_ID,))]


def course(conn, kg, subject):
    rows = conn.execute("""
        SELECT q.id,q.kp_primary,q.question_type,q.stem,q.answer,q.analysis,i.detail,
               r.grade,r.ts,EXISTS(SELECT 1 FROM study_notes n WHERE n.qid=q.id) annotated
        FROM questions q LEFT JOIN paper_items i ON i.qid=q.id
        LEFT JOIN reviews r ON r.id=(SELECT MAX(x.id) FROM reviews x WHERE x.user_id=? AND x.question_id=q.id)
        WHERE q.subject=? AND (q.source='user' OR EXISTS(SELECT 1 FROM study_notes n WHERE n.qid=q.id))
        ORDER BY i.paper IS NULL,i.paper,i.number,q.created_at DESC,q.id""", (USER_ID, subject))
    items = []
    for r in rows:
        d = dict(r)
        d["detail"] = json.loads(d["detail"]) if d["detail"] else None
        node = kg.node(d["kp_primary"])
        d["topic"] = node["name"]
        d["chapter"] = d["detail"]["paper"] if d["detail"] else study.chapter(node)
        grade = d["grade"]
        d["status"] = ("missing" if not (d["answer"] or "").strip() else
                       ("passed" if grade >= 3 else "retry") if grade is not None else
                       "retry" if d["question_type"] == "错题" or d["annotated"] else "new")
        items.append(d)
    recent = [dict(r) for r in conn.execute("""
        SELECT id,paper,created,score,total,seconds FROM paper_results WHERE subject=? ORDER BY id DESC LIMIT 20""",
        (subject,))]
    drafts = [dict(r) for r in conn.execute(
        "SELECT paper,updated,seconds,answers FROM paper_drafts WHERE subject=?", (subject,))]
    for d in drafts:
        d["answers"] = json.loads(d["answers"])
    return {"items": items, "counts": dict(Counter(i["status"] for i in items)),
            "results": recent, "drafts": drafts, "subject": subject}


def record_paper(conn, kg, subject, body, final):
    """按原始分值核对逐问自评。同一题一天只把第一次评分计入记忆模型。"""
    from .plan import task_for_record
    from .scheduler import grade_review

    paper = study.checked(body.get("paper"), 80, True)
    seconds = integer(body.get("seconds"), 0, 365 * 86400)
    answers = body.get("answers")
    keys = {r[0]: json.loads(r[1])["points"] for r in conn.execute(
        "SELECT qid,detail FROM paper_items WHERE subject=? AND paper=? ORDER BY number", (subject, paper))}
    if not keys or not isinstance(answers, dict) or set(keys) != set(answers):
        raise ValueError("试卷内容有变，请重新打开本卷")
    answers = {k: study.checked(v, 6000) for k, v in answers.items()}
    now = now_str()
    if not final:
        conn.execute("INSERT OR REPLACE INTO paper_drafts VALUES(?,?,?,?,?)",
                     (subject, paper, now, seconds, encode(answers)))
        return {"saved": True}
    marks = body.get("marks")
    if not isinstance(marks, dict) or set(marks) != set(keys):
        raise ValueError("请填写每一道题的自评分")
    responses = {}
    total = score = updated = 0
    for qid, maxima in keys.items():
        values = marks[qid]
        if not isinstance(values, list) or len(values) != len(maxima):
            raise ValueError("小问数量不一致")
        earned = sum(integer(v, 0, m) for v, m in zip(values, maxima))
        score += earned
        total += sum(maxima)
        responses[qid] = dict(work=answers[qid], marks=values, points=maxima)
        if conn.execute("SELECT 1 FROM finished WHERE day=? AND qid=?", (now[:10], qid)).fetchone():
            continue
        kid = get_question(conn, qid)["kp_primary"]
        task = task_for_record(conn, kg, qid, kid, subject)
        task["kind"] = "整卷自测"
        fraction = earned / sum(maxima)
        grade = 4 if fraction == 1 else 3 if fraction >= .8 else 2 if fraction >= .6 else 1
        conn.execute("INSERT INTO finished VALUES(?,?,?,?)", (now[:10], qid, subject, encode(task)))
        grade_review(conn, kg, kid, grade, qid)
        updated += 1
    conn.execute("INSERT INTO paper_results(subject,paper,created,score,total,seconds,responses) VALUES(?,?,?,?,?,?,?)",
                 (subject, paper, now, score, total, seconds, encode(responses)))
    conn.execute("DELETE FROM paper_drafts WHERE subject=? AND paper=?", (subject, paper))
    study.clear_plan(conn, subject)
    return {"score": score, "total": total, "updated": updated, "count": len(keys)}
