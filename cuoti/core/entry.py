"""单题表单和成套作业共用的个人题目录入流程，事务由调用者管理。"""
import json
import re

from . import quality, webkb
from .counterexamples import from_question
from .db import now_str
from .embed import pack, vectorize
from .kg import KnowledgeGraph
from .text import split_stem
from .trace import apply_error_evidence, infer


class EntryError(ValueError):
    """可以直接展示给录题人的校验提示。"""


def _next_qid(conn) -> str:
    last = conn.execute(
        "SELECT MAX(CAST(substr(id,2) AS INTEGER)) FROM questions WHERE id LIKE 'Q%'"
    ).fetchone()[0]
    return f"Q{(last or 0) + 1:03d}"


def create_question(conn, body, *, kg=None, index=None, paper=None, refresh_id=None):
    # 保留向量下标和分段。分词、判重和公式提取各自做规范化处理。
    stem = (body.get("stem") or "").strip()
    if not stem:
        raise EntryError("题干不能为空")
    subject = (body.get("subject") or "").strip()
    custom_kp = (body.get("custom_kp") or "").strip()
    if not 0 < len(subject) <= 40 or len(stem) > (11002 if paper else 6000) or len(custom_kp) > 64:
        raise EntryError("请检查科目、题干和知识点长度")
    if refresh_id is None:
        match = quality.exact(conn, subject, stem)
        if match:
            return dict(qid=match["id"], duplicate=True, context_changed=False, mastery_updates={})
        qid = _next_qid(conn)
    else:
        # 升级复用原题的编号、考点及个人作答。只有内部作业迁移能指定编号。
        previous = conn.execute("SELECT * FROM questions WHERE id=? AND subject=? AND source='user'",
                                (refresh_id, subject)).fetchone()
        if not paper or not previous or quality.canonical(previous["stem"]) != quality.canonical(stem):
            raise EntryError("原题与当前题干不一致")
        qid, stem = refresh_id, previous["stem"]
        custom_kp = ""
        body = {**body, "kp_ids": [previous["kp_primary"]]}
    kp_ids = list(dict.fromkeys(body.get("kp_ids") or []))
    auto_created = False
    if len(kp_ids) > 6 or any(not isinstance(k, str) for k in kp_ids):
        raise ValueError()
    if kg is None and (kp_ids or not custom_kp):
        kg = KnowledgeGraph.load(conn)
    if any(k.startswith("draft_") for k in kp_ids):
        try:
            kp_ids = webkb.resolve_drafts(conn, subject, kp_ids)
        except ValueError:
            raise EntryError("候选知识点已失效，请重新识别")
        kg = KnowledgeGraph.load(conn)
        auto_created = True
    if any(not kg.has(k) or kg.node(k)["subject"] != subject for k in kp_ids):
        raise EntryError("知识点须属于当前科目，最多选择六个")
    if custom_kp:
        if paper:
            kid = webkb.insert_node(conn, subject, custom_kp, paper["paper"], paper["title"],
                                    [paper["title"], paper["kind"]])
        else:
            kid = webkb.insert_node(conn, subject, custom_kp)
        kg = KnowledgeGraph.load(conn)
        kp_ids = list(dict.fromkeys([kid, *kp_ids]))[:6]
    if not kp_ids:
        if index is None:
            from .retrieve import HybridIndex
            index = HybridIndex(conn, kg)
        kp_ids = [c["id"] for c in index.search_kps(stem, 1, subject=subject)]
    if not kp_ids:
        auto = webkb.auto_supplement(conn, kg, subject, stem)
        if auto:
            kp_ids = [c["id"] for c in auto]
            kg = KnowledgeGraph.load(conn)
            auto_created = True
    if not kp_ids:
        raise EntryError("未能关联知识点，自动补充失败，请稍后重试")
    primary = kp_ids[0]
    plain, formulas = split_stem(stem)
    if body.get("formulas"):
        formulas = body["formulas"]
    answer = str(body.get("answer") or "").strip()
    if not answer:
        from .question_gen import answer_question

        answer = answer_question(conn, kg, primary, stem)
    if len(answer) > (8000 if paper else 1800) or quality.check_answer(stem, answer) == "冲突":
        raise EntryError("答案与验算结果冲突，请核对")
    if (
        not isinstance(formulas, list)
        or len(formulas) > 100
        or any(not isinstance(f, str) for f in formulas)
    ):
        raise ValueError()
    image = body.get("image_path") or ""
    if image and not re.fullmatch(r"/(?:uploads|demo)/[\w.-]+\.(?:png|jpg|jpeg)", image):
        raise ValueError()
    if not 0.0 <= float(body.get("difficulty", 0.5)) <= 1:
        raise ValueError()
    analysis = body.get("analysis", "")
    if analysis is None:
        analysis = ""
    steps = body.get("solution_steps", [])
    if steps is None:
        steps = []
    if not isinstance(analysis, str) or len(analysis) > 8000:
        raise ValueError("解析格式有误或过长")
    if not isinstance(steps, list) or len(steps) > 100 or any(not isinstance(s, str) or len(s) > 1000 for s in steps):
        raise ValueError("解题步骤须为文字列表")
    if steps:
        analysis = "\n".join(f"{i + 1}. {s}" for i, s in enumerate(steps))
    emb = vectorize(stem)
    qtype = str(body.get("question_type") or "普通题").strip()
    if qtype not in ("错题", "普通题", "例题"):
        raise ValueError()
    ocr_score = body.get("ocr_confidence")
    if ocr_score is not None and not 0 <= float(ocr_score) <= 1:
        raise ValueError()
    conn.execute(
        "INSERT INTO questions(id,subject,stem,plain,formulas,answer,analysis,image_path,"
        "ocr_engine,ocr_confidence,kp_primary,kp_tags,error_type,error_cause,difficulty,"
        "source,question_type,engine,created_at,embedding) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
        + (""" ON CONFLICT(id) DO UPDATE SET plain=excluded.plain,embedding=excluded.embedding,
            answer=CASE WHEN trim(coalesce(questions.answer,''))='' THEN excluded.answer ELSE questions.answer END,
            analysis=CASE WHEN trim(coalesce(questions.analysis,''))='' THEN excluded.analysis ELSE questions.analysis END,
            engine=CASE WHEN questions.engine='course' THEN excluded.engine ELSE questions.engine END
            """ if refresh_id is not None else ""),
        (
            qid,
            subject,
            stem,
            plain,
            json.dumps(formulas, ensure_ascii=False),
            answer,
            analysis,
            body.get("image_path") or "",
            body.get("ocr_engine") or "manual",
            body.get("ocr_confidence"),
            primary,
            json.dumps(kp_ids, ensure_ascii=False),
            (body.get("error_type") or "程序性错误") if qtype == "错题" else "",
            (body.get("error_cause") or "") if qtype == "错题" else "",
            float(body.get("difficulty", 0.5)),
            "user",
            qtype,
            body.get("engine") or "offline-rule",
            now_str(),
            pack(emb),
        ),
    )
    quality.index_question(conn, qid, subject, stem)
    conn.execute("DELETE FROM plans")
    t = infer(
        conn,
        kg,
        kp_ids,
        error_type=(body.get("error_type") or "程序性错误") if qtype == "错题" else "",
        question_id=qid,
        save=qtype == "错题",
    )
    # 可用反例核验的题目只使用已确认的考点，不再连带扣减推测的先修点。
    updates = {}
    if qtype == "错题":
        supported = from_question({"id": qid, "subject": subject, "stem": stem})
        updates = apply_error_evidence(conn, kg, t, direct_only=bool(supported))
    for kid, change in updates.items():
        change["name"] = kg.name(kid)
    return dict(qid=qid, duplicate=False, context_changed=bool(custom_kp or auto_created),
                trace=t, mastery_updates=updates)
