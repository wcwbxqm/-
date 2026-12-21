"""按个人档案导入课程题、整卷作答与逐问自评。"""
from collections import Counter
import hashlib
import json
from pathlib import Path

from . import entry, quality, study
from .db import USER_ID, get_question, now_str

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


RESOURCE_DIR = Path(__file__).resolve().parents[1] / "resources"
DEMO_FILES = (
    ("distributed_computing_2026_v2", RESOURCE_DIR / "distributed_computing_2026.json"),
    ("computer_graphics_2026_v1", RESOURCE_DIR / "computer_graphics_2026.json"),
)
DEMO_FILE = DEMO_FILES[0][1]
DEMO_PRACTICE_KEY = "demo_course_practice_v1"
DEMO_PRACTICE_SUBJECT = "计算机图形学"
DEMO_ANSWER_FIX_KEY = "computer_graphics_2026_answers_v2"
DEMO_ANSWER_OLD_HASHES = {
    ("作业 1 · 图形基础与变换", 3): {
        "answer": "b50429307c0b214a68ea0e6be9ca65b3464a198fc3b67ee6185495714aeb2620",
    },
    ("作业 1 · 图形基础与变换", 4): {
        "analysis": "16353c58b636dc4e1f493ecc71c24477a1ee2196483c705d18365933463efb50",
    },
    ("作业 1 · 图形基础与变换", 6): {
        "answer": "4f7072a0b1257ad4e8523341fca3809ac00cb6cd58e2868673b9f5e0582d4542",
    },
    ("作业 2 · 三维渲染与着色", 2): {
        "answer": "eda957bce48fa57b70bc1fd16292b41a5b53dd869fb8c7bf39052e8fa7b2d01e",
        "analysis": "04e4f2d54c080cf9a0b8691ac9132b7507dff6529d1f759d6bb3535b73471761",
    },
    ("作业 2 · 三维渲染与着色", 3): {
        "answer": "ecbcd4acbc50b6185f16791f3c85db359f7d77e81f0369dd30f827cb5a98bbc8",
        "analysis": "efd9d68f0ae1d19157ae36b141307fcd57a4aa535b671523f458ab25d803aea3",
    },
    ("作业 2 · 三维渲染与着色", 4): {
        "answer": "03ca34d4ed3436548d72cff0aff26f9c9e0066da1fea2f7174023d994a6984f4",
        "analysis": "d6cb04346c83f2438d8c73e4c5fc93393ca3078950feef212f97b927086729a8",
    },
}


def _digest(value):
    return hashlib.sha256(str(value or "").strip().encode("utf-8")).hexdigest()


def _import_demo_body(conn, body, key):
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
        if any(n not in expected or quality.canonical(expected[n]) != quality.canonical(stem)
               for n, stem in existing[paper].items()):
            # 旧版已为同名冲突另建过示例卷时，继续使用该卷名。
            prior = next((name for name, rows in existing.items()
                          if name.startswith(paper + "（示例") and rows == expected), None)
            if prior:
                for item in items:
                    item["paper"] = prior
                continue
            name = paper + "（示例）"
            index = 2
            while name in existing:
                name = f"{paper}（示例 {index}）"
                index += 1
            for item in items:
                item["paper"] = name
    import_course(conn, body, demo=True)
    conn.execute("INSERT INTO settings(k,v) VALUES(?, '1')", (key,))


def _remove_legacy_demo_practice(conn):
    """只移除能确认由旧版图形学示例自动生成的评分，不碰真实作答。"""
    if not conn.execute("SELECT 1 FROM settings WHERE k=?", (DEMO_PRACTICE_KEY,)).fetchone():
        return 0
    rows = conn.execute(
        """SELECT r.id,r.kp_id,r.ts FROM reviews r JOIN questions q ON q.id=r.question_id
           WHERE r.user_id=? AND q.subject=? AND r.source='review'
             AND NOT EXISTS (SELECT 1 FROM finished f WHERE f.qid=r.question_id)""",
        (USER_ID, DEMO_PRACTICE_SUBJECT),
    ).fetchall()
    if not rows:
        return 0
    affected = set()
    for row in rows:
        affected.add(row["kp_id"])
        conn.execute("DELETE FROM reviews WHERE id=?", (row["id"],))
        conn.execute("DELETE FROM evidence WHERE kp=? AND ts=?", (row["kp_id"], row["ts"]))
    for kid in affected:
        if not conn.execute(
            "SELECT 1 FROM reviews WHERE user_id=? AND kp_id=? LIMIT 1", (USER_ID, kid)
        ).fetchone():
            conn.execute(
                "UPDATE mastery SET p_mastery=0.5,stability=1.0,difficulty=4.8,"
                "last_review=NULL,next_review=NULL,reps=0,lapses=0 WHERE user_id=? AND kp_id=?",
                (USER_ID, kid),
            )
    conn.execute("DELETE FROM plans")
    conn.execute("INSERT OR REPLACE INTO settings VALUES(?, '1')", ("demo_course_practice_removed_v1",))
    return len(rows)


def _migrate_demo_answers(conn):
    """只更新仍等于旧版内置答案的记录；用户改过的答案和解析保持不动。"""
    if conn.execute("SELECT 1 FROM settings WHERE k=?", (DEMO_ANSWER_FIX_KEY,)).fetchone():
        return 0
    subject = DEMO_PRACTICE_SUBJECT
    data = json.loads(DEMO_FILES[1][1].read_text(encoding="utf-8"))
    changed = 0
    for item in data["questions"]:
        old = DEMO_ANSWER_OLD_HASHES.get((item["paper"], item["number"]))
        if not old:
            continue
        row = conn.execute(
            """SELECT q.id,q.answer,q.analysis FROM paper_items i JOIN questions q ON q.id=i.qid
               WHERE i.subject=? AND i.paper=? AND i.number=?""",
            (subject, item["paper"], item["number"]),
        ).fetchone()
        if not row:
            continue
        updates = {}
        if "answer" in old and _digest(row["answer"]) == old["answer"] and row["answer"] != item["answer"]:
            updates["answer"] = item["answer"]
        if "analysis" in old and _digest(row["analysis"]) == old["analysis"] and row["analysis"] != item["analysis"]:
            updates["analysis"] = item["analysis"]
        if updates:
            conn.execute(
                "UPDATE questions SET " + ",".join(f"{field}=?" for field in updates) + " WHERE id=?",
                (*updates.values(), row["id"]),
            )
            changed += 1
    conn.execute("INSERT OR REPLACE INTO settings VALUES(?, '1')", (DEMO_ANSWER_FIX_KEY,))
    if changed:
        conn.execute("DELETE FROM plans")
    return changed


def install_demo(conn):
    """按单题录入流程保存作业；不伪造任何历史评分。"""
    for key, path in DEMO_FILES:
        if conn.execute("SELECT 1 FROM settings WHERE k=?", (key,)).fetchone():
            continue
        _import_demo_body(conn, json.loads(path.read_text(encoding="utf-8")), key)
    _remove_legacy_demo_practice(conn)
    _migrate_demo_answers(conn)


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
        old = conn.execute("""SELECT q.id,q.stem FROM paper_items i JOIN questions q ON q.id=i.qid
                            WHERE i.subject=? AND i.paper=? AND i.number=?""", (sub, paper, num)).fetchone()
        if old:
            if quality.canonical(old["stem"]) != quality.canonical(stem):
                raise ValueError(f"{paper} 第 {num} 题与已有题目冲突。请核对卷名和题号")
            if not demo:
                continue
        refresh_id = old["id"] if old else None
        if demo and not old:
            match = quality.exact(conn, sub, stem)
            if match:
                # 同一原题若已归入另一份卷，不改变旧卷的归属。
                if conn.execute("SELECT 1 FROM paper_items WHERE qid=?", (match["id"],)).fetchone():
                    continue
                refresh_id = match["id"]
        fields = dict(subject=sub, stem=stem, custom_kp=topic, answer=answer, analysis=analysis,
                      question_type="普通题", difficulty=min(.95, .25 + sum(points) / 40))
        result = entry.create_question(conn, fields, paper=detail, refresh_id=refresh_id)
        if result["duplicate"]:
            # 同一道题已存在于个人题库（可能不在课程卷中）：保留用户原题，跳过本项。
            continue
        if not old:
            conn.execute("INSERT INTO paper_items VALUES(?,?,?,?,?)",
                         (result["qid"], sub, paper, num, encode(detail)))
            inserted += 1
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
