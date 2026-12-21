"""只将可验算或经两次独立请求得到相同答案的练习用于排期。"""

import json
import os

from . import llm, quality, webkb
from .db import get_preferences


def _solve_again(subject, stem):
    response = llm.chat_json(
        '独立求解题目，只输出 JSON {"answer":"最终结果"}。无法确定时返回空字符串。',
        json.dumps({"subject": subject, "stem": stem}, ensure_ascii=False),
    )
    return quality.Solution.model_validate(response).answer


def answer_question(conn, kg, kp_id, stem):
    simple = quality.solve(stem)
    if simple:
        return simple
    subject = kg.node(kp_id)["subject"]
    row = quality.exact(conn, subject, stem)
    if row and row["answer"]:
        return row["answer"]
    if llm.status()["enabled"]:
        try:
            answer = _solve_again(subject, stem)
            if quality.check_answer(stem, answer) != "冲突" and quality.canonical(
                answer
            ) == quality.canonical(_solve_again(subject, stem)):
                return answer
        except (llm.LLMError, ValueError):
            pass
    return ""


def generate_question(conn, kg, kp_id):
    node = kg.node(kp_id)
    subject, name = node["subject"], node["name"]
    refs = webkb.exercise_links(subject, name)
    if llm.status()["enabled"]:
        prefs = get_preferences(conn)
        try:
            data = llm.chat_json(
                '围绕指定考点出一道可独立作答的短题，题干须提及指定考点或别名，题干不写答案，answer只给最终结果，难度0.2到0.95。返回 JSON {"stem":"题干","answer":"答案","difficulty":0.5,"error_type":"概念性错误"}。',
                json.dumps(
                    {
                        "subject": subject,
                        "topic": name,
                        "focus": prefs["focus"],
                        "preferences": prefs["study_prompt"],
                    },
                    ensure_ascii=False,
                ),
            )
            q = quality.Exercise.model_validate(data).model_dump()
            terms = [name, *node["aliases"].split()]
            in_topic = any(t.casefold() in q["stem"].casefold() for t in terms if len(t) > 1 or t == name)
            if not in_topic and not (
                kp_id in ("dx_jixian", "dx_yiyuanweiji", "dx_duoyuanweiji",
                          "dx_xianxingdaishu", "dx_gailvlun", "dx_shulitongji")
                and quality.solve(q["stem"])
            ):
                raise ValueError()
            if quality.repeated(conn, subject, kp_id, q["stem"]):
                raise ValueError()
            status = quality.check_answer(q["stem"], q["answer"])
            if status == "冲突":
                raise ValueError()
            if status != "本地验算":
                if quality.canonical(_solve_again(subject, q["stem"])) != quality.canonical(q["answer"]):
                    raise ValueError()
                status = "同一模型两次结果一致，待核对"
            if os.getenv("LLM_VERIFY") == "1":
                result = quality.Verdict.model_validate(
                    llm.chat_json(
                        '审查题意、学科匹配和参考答案，返回 JSON {"ok":true,"reason":"核对理由"}。',
                        json.dumps({"topic": name, "exercise": q}, ensure_ascii=False),
                        temperature=0.0,
                    )
                )
                if not result.ok:
                    raise ValueError()
            conn.execute(
                "INSERT OR IGNORE INTO generated VALUES(?,?,?)",
                (subject, quality.fingerprint(q["stem"]), q["stem"]),
            )
            q.update(source="模型出题", verification=status)
        except (ValueError, llm.LLMError):
            q = None
    else:
        q = None
    if not q:
        desc = node["description"].strip()
        if desc and desc != name and not desc.startswith(("用户录入", "系统在录入「")):
            q = {"stem": f"请简述「{name}」的含义或基本规律。", "answer": desc}
        else:
            row = conn.execute(
                "SELECT stem,answer FROM questions WHERE kp_primary=? AND TRIM(answer)!='' ORDER BY rowid DESC LIMIT 1",
                (kp_id,),
            ).fetchone()
            if not row:
                return {"stem": "", "answer": ""}
            q = {"stem": f"根据题干，指出主要考点。{row[0]}", "answer": name}
        q.update(source="知识库练习", difficulty=0.35, error_type="概念性错误", verification="知识库参考")
    if refs:
        q.update(reference_url=refs[0]["url"], reference_title=refs[0]["title"])
    return q
