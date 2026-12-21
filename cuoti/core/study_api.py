"""本机已登录会话下的个人复习接口。"""
import json

from . import study, materials, ocr, courses
from .plan import task_for_record


def dispatch(conn, kg, method, path, params):
    subject = study.checked(params.get("subject"), 40, True)
    if method == "POST" and path == "/api/study/import-course":
        return courses.import_course(conn, params)
    if not any(n["subject"] == subject for n in kg.nodes.values()):
        raise ValueError("请先选择已有科目")
    get = params.get
    if method == "GET":
        if path == "/api/study/course":
            return courses.course(conn, kg, subject)
        if path == "/api/study/result":
            row = conn.execute("SELECT * FROM paper_results WHERE subject=? AND id=?",
                               (subject, int(get("id")))).fetchone()
            if row is None:
                raise ValueError("没有这次自测")
            return {**dict(row), "responses": json.loads(row["responses"])}
        if path == "/api/study":
            return study.overview(conn, kg, subject)
        if path == "/api/study/materials":
            return {"documents": materials.catalog(conn, subject)}
        if path == "/api/study/pages":
            return materials.search(conn, kg, subject, get("q", ""), get("kp", ""),
                                    int(get("doc", 0)), int(get("seq", 0)))
        if path == "/api/study/task":
            return task_for_record(conn, kg, get("qid"), get("kp"), subject)
    elif method == "POST":
        if path in ("/api/study/draft", "/api/study/submit"):
            return courses.record_paper(conn, kg, subject, params, path.endswith("/submit"))
        if path == "/api/study/note":
            return study.save_note(conn, kg, subject, params)
        if path == "/api/study/analyze":
            return study.analyze_work(conn, kg, subject, params)
        if path == "/api/study/ocr":
            result = ocr.analyze(materials.decode(params.get("data")))
            if not result["text"]:
                raise ValueError("未能识别步骤，请粘贴或输入文字")
            return {"text": result["text"][:4000]}
        if path == "/api/study/exam":
            return study.save_goal(conn, kg, subject, params)
        if path == "/api/study/materials/analyze":
            return materials.analyze(conn, kg, subject, get("doc"))
        if path == "/api/study/materials":
            return materials.upload(conn, subject, params)
        if path == "/api/study/remove":
            return materials.remove(conn, subject, get("doc"))
    raise ValueError("不支持的操作")
