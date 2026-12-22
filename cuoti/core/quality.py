"""入库指纹、候选复核与有限范围的精确验算。"""

from __future__ import annotations

import ast
import hashlib
import operator
import re
from collections import Counter
from difflib import SequenceMatcher
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .text import normalize, tokenize

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Error = Literal["概念性错误", "程序性错误", "计算性错误", "审题错误", "策略性错误", "表达性错误"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False, strict=True)


class Exercise(Strict):
    stem: str = Field(min_length=6, max_length=1500)
    answer: str = Field(min_length=1, max_length=1800)
    analysis: str = Field(default="", max_length=1800)
    difficulty: float = Field(ge=0.2, le=0.95)
    error_type: Error


class Verdict(Strict):
    ok: bool
    reason: str = Field(min_length=1, max_length=400)


class Solution(Strict):
    answer: str = Field(min_length=1, max_length=1800)


class Topic(Strict):
    id: Name
    name: Name
    confidence: float = Field(default=0.5, ge=0, le=1)


class Parsed(Strict):
    subject: Name
    stem: str = Field(min_length=1, max_length=6000)
    knowledge_points: list[Topic] = Field(min_length=1, max_length=3)
    formulas: list[Annotated[str, Field(max_length=450)]] = Field(default_factory=list, max_length=8)
    answer: str = Field(default="", max_length=1800)
    difficulty: float = Field(ge=0.2, le=0.95)
    error_type: Error
    error_cause: str = Field(min_length=1, max_length=500)
    solution_steps: list[Annotated[str, Field(max_length=500)]] = Field(default_factory=list, max_length=6)
    confidence: float = Field(default=0.5, ge=0, le=1)


class Node(Strict):
    name: Name
    description: str = Field(min_length=3, max_length=400)
    chapter: Name
    prerequisites: list[Name] = Field(default_factory=list, max_length=6)
    aliases: list[Name] = Field(default_factory=list, max_length=6)
    pages: list[int | str] = Field(default_factory=list, max_length=64)
    evidence: str = Field(default="", max_length=800)
    confidence: float = Field(default=0.5, ge=0, le=1)


class Outline(Strict):
    nodes: list[Node] = Field(min_length=1, max_length=30)


def canonical(s):
    # 保留运算符、字母大小写和数字，避免把不同参数的题误判为重题。
    return re.sub(r"\s+", "", normalize(s)).strip("。.?！!")


def fingerprint(s):
    return hashlib.sha256(canonical(s).encode()).hexdigest()


def index_question(conn, qid, subject, stem):
    conn.execute("INSERT OR IGNORE INTO seen VALUES(?,?,?)", (subject, fingerprint(stem), qid))
    terms = Counter(tokenize(stem[:5000]))
    conn.executemany(
        "INSERT OR REPLACE INTO qterms VALUES(?,?,?,?)", ((subject, t, qid, n) for t, n in terms.items())
    )


def exact(conn, subject, stem):
    return conn.execute(
        "SELECT q.id,q.answer,q.kp_primary FROM seen s JOIN questions q ON s.qid=q.id WHERE s.subject=? AND fingerprint=?",
        (subject, fingerprint(stem)),
    ).fetchone()


def repeated(conn, subject, kp, stem):
    if (
        exact(conn, subject, stem)
        or conn.execute(
            "SELECT 1 FROM generated WHERE subject=? AND fingerprint=?", (subject, fingerprint(stem))
        ).fetchone()
    ):
        return True
    samples = conn.execute(
        "SELECT stem FROM questions WHERE subject=? AND kp_primary=? ORDER BY rowid DESC LIMIT 100",
        (subject, kp),
    )
    target = canonical(stem)
    numbers = re.findall(r"\d+", target)
    for row in list(samples) + list(
        conn.execute("SELECT stem FROM generated WHERE subject=? ORDER BY rowid DESC LIMIT 80", (subject,))
    ):
        text = canonical(row[0])
        if numbers == re.findall(r"\d+", text) and SequenceMatcher(None, target, text).ratio() > 0.91:
            return True
    return False


def arithmetic(s):
    s = normalize(s).strip("。? $").replace("−", "-")
    if len(s) > 100 or not re.fullmatch(r"[\d .()+\-*/]+", s):
        return None

    def calc(n):
        if isinstance(n, ast.Constant) and type(n.value) in (float, int):
            return Fraction(str(n.value))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -calc(n.operand)
        if isinstance(n, ast.BinOp):
            fn = {
                ast.Add: operator.add,
                ast.Sub: operator.sub,
                ast.Mult: operator.mul,
                ast.Div: operator.truediv,
            }[type(n.op)]
            return fn(calc(n.left), calc(n.right))
        raise ValueError()

    try:
        return calc(ast.parse(s, mode="eval").body)
    except (SyntaxError, ArithmeticError, KeyError, ValueError, RecursionError):
        return None


def solve(stem):
    s = canonical(stem).replace("$", "")
    m = re.fullmatch(
        r"(?:已知)?(?:二次)?函数y=x\^2([+-]\d*)x([+-]\d+)?[,。]?求(?:它的|其)?顶点坐标(?:及|和)最小值", s
    )
    if m and len(s) < 120:
        b, c = m.groups()
        x = Fraction(-int(b + "1" if b in ("+", "-") else b), 2)
        y = int(c or 0) - x * x
        return f"顶点 ({x},{y})，最小值 {y}。"
    base = re.fullmatch(
        r"(?:请)?(?:将|把)?(二|十六|十)进制(?:数)?([0-9A-Fa-f]{1,32})(?:转换成|转换为|转为|转)(二|十六|十)进制(?:数)?",
        s,
    )
    if base:
        a, n, b = base.groups()
        try:
            return format(int(n, {"二": 2, "十六": 16, "十": 10}[a]), {"二": "b", "十六": "X", "十": "d"}[b])
        except ValueError:
            return ""
    value = arithmetic(re.sub(r"^(?:请)?(?:计算|求值|求)[:：]?", "", s).rstrip("="))
    if value is not None:
        return str(value)
    m = re.fullmatch(r"(?:解(?:一元一次)?方程:?)?([+-]?\d*)x([+-]\d+)?=(-?\d+)", s)
    if m and len(s) < 80:
        a, b, c = m.groups()
        a = int(a + "1" if a in ("", "+", "-") else a)
        if a:
            return "x=" + str(Fraction(int(c) - int(b or 0), a))
    return ""


def check_answer(stem, answer):
    """返回可复算、待核对或明确冲突，拒绝将未知答案当作已证实。"""
    if not answer or not answer.strip():
        return "待补答案"
    if canonical(answer) == canonical(stem) or answer.strip() in {
        "略",
        "未知",
        "暂无",
        "无",
        "无法确定",
        "答案略",
    }:
        return "冲突"
    known = solve(stem)
    if known:
        if canonical(known) == canonical(answer):
            return "本地验算"
        if "进制" in stem:
            b = canonical(answer)
            if re.fullmatch(r"[0-9a-fA-F]+", b):
                return "本地验算" if known.upper().lstrip("0") == b.upper().lstrip("0") else "冲突"
            return "待人工核对"
        a = arithmetic(known.split("=")[-1])
        b = arithmetic(answer.split("=")[-1])
        if a is not None and b is not None:
            return "本地验算" if a == b else "冲突"
    return "待人工核对"
