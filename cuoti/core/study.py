"""个人学情。章节取自题目，错问按学生确认的考点归类，两者分开统计。"""
from collections import defaultdict
from datetime import date
import json

from . import llm
from .db import USER_ID, get_preferences, get_question, mastery_map, now_str

SCHEMA = """
CREATE TABLE IF NOT EXISTS study_notes(
  qid TEXT NOT NULL REFERENCES questions(id), part TEXT NOT NULL,
  kp TEXT NOT NULL REFERENCES knowledge_points(id), work TEXT NOT NULL,
  correction TEXT NOT NULL, updated TEXT NOT NULL, PRIMARY KEY(qid,part));
CREATE INDEX IF NOT EXISTS idx_study_kp ON study_notes(kp);
CREATE TABLE IF NOT EXISTS study_exams(
  subject TEXT PRIMARY KEY, deadline TEXT NOT NULL, minutes INTEGER NOT NULL, chapters TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS course_docs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT NOT NULL, name TEXT NOT NULL,
  digest TEXT NOT NULL, unit TEXT NOT NULL, total INTEGER NOT NULL, created TEXT NOT NULL,
  UNIQUE(subject,digest));
CREATE TABLE IF NOT EXISTS course_pages(
  doc_id INTEGER NOT NULL REFERENCES course_docs(id) ON DELETE CASCADE,
  seq INTEGER NOT NULL, content TEXT NOT NULL, PRIMARY KEY(doc_id,seq));
CREATE TABLE IF NOT EXISTS course_topics(
  doc_id INTEGER NOT NULL REFERENCES course_docs(id) ON DELETE CASCADE,
  name TEXT NOT NULL, kp_id TEXT, description TEXT NOT NULL DEFAULT '',
  pages TEXT NOT NULL DEFAULT '[]', engine TEXT NOT NULL DEFAULT '',
  evidence TEXT NOT NULL DEFAULT '', confidence REAL,
  verified INTEGER NOT NULL DEFAULT 1, pending_reason TEXT NOT NULL DEFAULT '',
  owned INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL, PRIMARY KEY(doc_id,name));
CREATE TABLE IF NOT EXISTS course_analysis(
  doc_id INTEGER PRIMARY KEY REFERENCES course_docs(id) ON DELETE CASCADE,
  next_window INTEGER NOT NULL DEFAULT 0, total_windows INTEGER NOT NULL DEFAULT 0,
  pages_done TEXT NOT NULL DEFAULT '[]', engine TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL);
"""

# 旧题库把整门 408 子课程存成一个章节，仅为展示和选考范围细分，不改原图。
SECTIONS = {
    "算法基础": "ds_complexity", "线性表": "ds_array ds_link",
    "栈与队列": "ds_stack ds_queue", "串": "ds_string", "树": "ds_tree ds_bst ds_heap",
    "图": "ds_graph ds_mst ds_shortest", "查找": "ds_hash", "排序": "ds_sort",
    "计算机概述": "co_perf", "数据表示与运算": "co_data co_float co_alu",
    "存储系统": "co_memory co_virtual", "指令系统": "co_isa",
    "处理器": "co_cpu co_pipeline", "总线与输入输出": "co_bus co_interrupt co_io",
    "系统概述": "os_overview", "进程与调度": "os_process os_schedule os_ipc",
    "同步与死锁": "os_sync os_deadlock", "内存管理": "os_memory os_vmem",
    "文件与设备": "os_fs os_disk os_io", "系统安全": "os_security",
    "网络概述": "cn_overview", "物理层": "cn_physical", "数据链路层": "cn_datalink cn_mac",
    "网络层": "cn_ip cn_ipv6 cn_routing", "传输层": "cn_tcp cn_udp cn_congestion",
    "应用层": "cn_app", "网络安全": "cn_security",
}
CHAPTER = {"cs_" + k: title for title, keys in SECTIONS.items() for k in keys.split()}


def chapter(node):
    return CHAPTER.get(node["id"]) or node.get("chapter") or "未分章"


def checked(value, limit, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError("请检查内容是否完整或过长")
    return value.strip()


def topic(kg, subject, kid):
    if not kg.has(kid) or kg.node(kid)["subject"] != subject:
        raise ValueError("请选择本学科内的知识点")
    return kg.node(kid)


def question(conn, subject, qid):
    q = get_question(conn, checked(qid, 90, True))
    if not q or q["subject"] != subject:
        raise ValueError("未找到本学科题目")
    return q


def notes(conn, qid):
    return [dict(r) for r in conn.execute(
        "SELECT n.*,k.name FROM study_notes n JOIN knowledge_points k ON k.id=n.kp "
        "WHERE n.qid=? ORDER BY n.rowid", (qid,))]


def save_note(conn, kg, subject, body):
    q = question(conn, subject, body.get("qid"))
    part = checked(body.get("part", ""), 60) or "整题"
    key = (q["id"], part)
    if body.get("remove") is True:
        conn.execute("DELETE FROM study_notes WHERE qid=? AND part=?", key)
    else:
        kid = checked(body.get("kp"), 100, True)
        topic(kg, subject, kid)
        work = checked(body.get("work", ""), 4000)
        correction = checked(body.get("correction", ""), 1500)
        if not work and not correction:
            raise ValueError("请填写自己的作答或订正")
        conn.execute(
            "INSERT INTO study_notes VALUES(?,?,?,?,?,?) ON CONFLICT(qid,part) DO UPDATE SET "
            "kp=excluded.kp,work=excluded.work,correction=excluded.correction,updated=excluded.updated",
            (*key, kid, work, correction, now_str()),
        )
    # 订正不算一次评分，避免同一条作答反复扣分。
    clear_plan(conn, subject)
    return {"notes": notes(conn, q["id"])}


def analyze_work(conn, kg, subject, body):
    q = question(conn, subject, body.get("qid"))
    work = checked(body.get("work"), 4000, True)
    if not llm.status()["enabled"]:
        raise ValueError("当前未配置模型，可直接记录作答和订正")
    choices = {k: n["name"] for k, n in kg.nodes.items() if n["subject"] == subject}
    prompt = (
        "请对照题干和参考答案，按顺序核对学生的解题步骤。只反馈第一处有原文依据的错误。"
        "若缺少步骤、参考有歧义、仅凭结果或无法判定，返回空对象。"
        "仅返回 JSON，字段 quote 原样引用有问题的学生步骤、reason 具体原因和正确思路、"
        "kp 从给定知识点编号中选取最匹配的一项。不要推测学生动机。"
    )
    try:
        result = llm.chat_json(prompt, json.dumps({
            "题目": q["stem"], "小问": checked(body.get("part", ""), 60),
            "参考": q["answer"], "学生作答": work, "知识点": choices,
        }, ensure_ascii=False), temperature=0)
    except llm.LLMError as exc:
        raise ValueError("模型暂不可用，作答仍可手动保存") from exc
    quote = checked(result.get("quote") or "", 1000)
    reason = checked(result.get("reason") or "", 1200)
    if not quote or quote not in work or not reason or not isinstance(result.get("kp"), str) or result["kp"] not in choices:
        return {"uncertain": True}
    return {"quote": quote, "reason": reason, "kp": result["kp"]}


def records(conn, kg, subject, include_all=False):
    # include_all=True 时与题库/考试计划共用全部课程题目；默认仍只列个人错题和笔记题。
    # 一道错题有分问记录后，整题占位自动退出。
    rows = conn.execute("""
        SELECT q.id AS qid,q.stem,q.answer,q.analysis,q.kp_primary,q.source,q.error_cause,q.question_type,i.paper,i.detail,
               COALESCE(n.kp,q.kp_primary) AS kp,COALESCE(n.part,'整题') AS part,
               n.work,n.correction,COALESCE(n.updated,q.created_at) AS updated
        FROM questions q LEFT JOIN study_notes n ON n.qid=q.id
        LEFT JOIN paper_items i ON i.qid=q.id
        WHERE q.subject=? AND (? OR n.qid IS NOT NULL
                               OR (q.source='user' AND q.question_type='错题'))
        ORDER BY i.paper IS NULL,i.paper,i.number,updated DESC,q.id,n.rowid""", (subject, int(include_all)))
    for row in rows:
        item = dict(row)
        if not kg.has(item["kp"]) or kg.node(item["kp"])["subject"] != subject:
            continue
        item["chapter"] = item["paper"] or chapter(kg.node(item["kp_primary"]))
        detail = item.pop("detail")
        item["score"] = sum(json.loads(detail)["points"]) if detail else 0
        item["name"] = kg.name(item["kp"])
        item["confirmed"] = item["work"] is not None
        yield item


def personal_items(conn, kg, subject, include_bank=False):
    """按原题去重。默认只列个人题目；include_bank 时包含内置样题等全部题库题目。"""
    rows = conn.execute(f"""
        SELECT q.id,q.question_type,q.kp_primary,q.source,substr(q.stem,1,90) short,
               trim(coalesce(q.answer,''))<>'' ready,i.paper,i.number,i.detail,r.grade,
               n.kp note_kp
        FROM questions q
        LEFT JOIN paper_items i ON i.qid=q.id
        LEFT JOIN study_notes n ON n.qid=q.id
        LEFT JOIN reviews r ON r.id=(SELECT MAX(x.id) FROM reviews x
                                     WHERE x.user_id=? AND x.question_id=q.id)
        WHERE q.subject=? {'' if include_bank else "AND (q.source='user' OR n.qid IS NOT NULL)"}
        ORDER BY i.paper IS NULL,i.paper,i.number,q.created_at DESC,q.id,n.rowid
    """, (USER_ID, subject))
    items = {}
    for row in rows:
        qid = row["id"]
        kid = row["note_kp"] or row["kp_primary"]
        if not kg.has(kid) or kg.node(kid)["subject"] != subject:
            continue
        if qid not in items:
            detail = json.loads(row["detail"]) if row["detail"] else {}
            items[qid] = dict(qid=qid, kp=kid, name=kg.name(kid), topics=[],
                              chapter=row["paper"] or chapter(kg.node(row["kp_primary"])),
                              title=detail.get("title") or row["short"], number=row["number"],
                              score=sum(detail.get("points", [])), ready=bool(row["ready"]),
                              grade=row["grade"], question_type=row["question_type"])
        if kid not in items[qid]["topics"]:
            items[qid]["topics"].append(kid)
    return list(items.values())


def assessed(conn):
    """只显示有实际评分或录入证据的掌握度。笔记本身不产生评分。"""
    return {r[0] for r in conn.execute("""
        SELECT kp_id FROM reviews WHERE user_id=?
        UNION SELECT kp_id FROM diagnostic_observations
        UNION SELECT q.kp_primary FROM questions q LEFT JOIN study_notes n ON q.id=n.qid
          WHERE q.source='user' AND q.question_type='错题'
            AND (n.kp IS NULL OR n.kp=q.kp_primary)""", (USER_ID,))}


def overview(conn, kg, subject, *, include_questions=True):
    history = defaultdict(list)
    for r in conn.execute("""
        SELECT r.kp_id,r.question_id,r.ts,r.grade,r.interval_days FROM reviews r
        JOIN knowledge_points k ON k.id=r.kp_id WHERE r.user_id=? AND k.subject=?
        ORDER BY r.ts DESC,r.id DESC""", (USER_ID, subject)):
        history[r["kp_id"]].append(dict(r))
    observed = assessed(conn)
    mastery = mastery_map(conn)
    errors = list(records(conn, kg, subject))
    per_topic = defaultdict(set)
    for e in errors:
        per_topic[e["kp"]].add(e["qid"])
    topics = {}
    for kid, node in kg.nodes.items():
        if node["subject"] != subject:
            continue
        h = history[kid]
        seen = kid in observed
        value = mastery.get(kid, {}).get("p_mastery") if seen else None
        topics[kid] = {
            "id": kid, "name": node["name"], "chapter": chapter(node), "description": node["description"],
            "mastery": round(value, 3) if value is not None else None,
            "errors": len(per_topic[kid]), "history": h[:8], "reviews": len(h),
            "last": h[0]["ts"] if h else None, "misses": sum(r["grade"] == 1 for r in h[:3]),
        }
    gate = get_preferences(conn)["gate"]
    for kid, row in topics.items():
        path = []
        for parent, edge in kg.ancestor_paths(kid, max_depth=3).items():
            prev = topics[parent]
            # 图谱给出关联，只有个人作答也支持时才建议先补。
            if prev["mastery"] is not None and prev["mastery"] < gate and (
                prev["errors"] or prev["misses"]
            ):
                path.append((edge["depth"], -edge["weight"], parent, edge["path"][::-1]))
        row["prereqs"] = [k for k, _ in kg.direct_prereqs(kid)]
        row["path"] = min(path)[-1] if path else [kid]
    papers = [r[0] for r in conn.execute("SELECT DISTINCT paper FROM paper_items WHERE subject=? ORDER BY paper", (subject,))]
    return {"topics": list(topics.values()), "papers": papers, "errors": errors, "goal": goal(conn, subject),
            "questions": personal_items(conn, kg, subject, include_bank=True) if include_questions else [],
            "subject": subject, "gate": gate, "model": llm.status()["enabled"]}


def clear_plan(conn, subject):
    conn.execute("DELETE FROM plans WHERE user_id=? AND date=?",
                 (USER_ID, now_str()[:10] + "|" + subject))


def goal(conn, subject):
    row = conn.execute("SELECT * FROM study_exams WHERE subject=?", (subject,)).fetchone()
    if not row:
        return None
    days = (date.fromisoformat(row["deadline"]) - date.today()).days
    return {**dict(row), "days": days, "chapters": json.loads(row["chapters"])}


def exam_coverage(conn, kg, subject):
    """按试卷列出考试范围内尚未练习或需巩固的题目及分值。"""
    target = goal(conn, subject)
    if not target:
        return None
    scope = set(target.get("chapters") or [])
    rows = conn.execute("""
        SELECT i.paper,i.number,i.detail,q.id,q.stem,q.answer,
               r.grade,r.ts
        FROM paper_items i JOIN questions q ON q.id=i.qid
        LEFT JOIN reviews r ON r.id=(SELECT MAX(x.id) FROM reviews x
                                     WHERE x.user_id=? AND x.question_id=q.id)
        WHERE i.subject=? ORDER BY i.paper,i.number
    """, (USER_ID, subject)).fetchall()
    papers = {}
    for row in rows:
        if scope and row["paper"] not in scope:
            continue
        detail = json.loads(row["detail"] or "{}")
        points = sum(detail.get("points") or [])
        grade = row["grade"]
        status = "passed" if grade is not None and grade >= 3 else (
            "needs" if grade is not None else "unpracticed")
        item = {
            "qid": row["id"], "number": row["number"], "title": detail.get("title") or "",
            "stem": row["stem"], "points": points, "status": status,
            "missing": not (row["answer"] or "").strip(),
            "source": detail.get("source") or "", "page": detail.get("page"),
            "kp": "", "grade": grade,
        }
        paper = papers.setdefault(row["paper"], {"paper": row["paper"], "unpracticed": [],
                                                  "needs": [], "passed": 0, "total_points": 0})
        paper["total_points"] += points
        if status == "unpracticed":
            paper["unpracticed"].append(item)
        elif status == "needs":
            paper["needs"].append(item)
        else:
            paper["passed"] += 1
    if not papers:
        return None
    output = []
    for paper in papers.values():
        paper["unpracticed_points"] = sum(q["points"] for q in paper["unpracticed"])
        paper["needs_points"] = sum(q["points"] for q in paper["needs"])
        output.append(paper)
    return {
        "papers": output,
        "unpracticed_count": sum(len(p["unpracticed"]) for p in output),
        "unpracticed_points": sum(p["unpracticed_points"] for p in output),
        "needs_count": sum(len(p["needs"]) for p in output),
        "needs_points": sum(p["needs_points"] for p in output),
        "total_points": sum(p["total_points"] for p in output),
    }


def save_goal(conn, kg, subject, body):
    if body.get("remove") is True:
        conn.execute("DELETE FROM study_exams WHERE subject=?", (subject,))
    else:
        deadline = date.fromisoformat(checked(body.get("deadline"), 10, True))
        if deadline < date.today() or deadline.year > date.today().year + 5:
            raise ValueError("请设置今天起五年内的考试日期")
        minutes = body.get("minutes")
        if type(minutes) is not int or not 10 <= minutes <= 480:
            raise ValueError("每天的复习时间须为 10 至 480 分钟")
        allowed = {chapter(n) for n in kg.nodes.values() if n["subject"] == subject}
        allowed.update(r[0] for r in conn.execute("SELECT DISTINCT paper FROM paper_items WHERE subject=?", (subject,)))
        chapters = body.get("chapters", [])
        if not isinstance(chapters, list) or any(not isinstance(c, str) or c not in allowed for c in chapters):
            raise ValueError("考试范围含其他学科的章节")
        conn.execute("INSERT OR REPLACE INTO study_exams VALUES(?,?,?,?)",
                     (subject, deadline.isoformat(), minutes, json.dumps(list(dict.fromkeys(chapters)))))
    clear_plan(conn, subject)
    return {"goal": goal(conn, subject)}
