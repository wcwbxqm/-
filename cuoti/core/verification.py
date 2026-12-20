"""独立于模型表达式的复算规则和题目条件检查。"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from fractions import Fraction

from .counterexamples import Invalid, same_value


def _same_length_scale(spec):
    """本地面积规则只适用于所有边及结果使用同一长度单位的题。"""
    scales = {"毫米": "mm", "厘米": "cm", "米": "m", "千米": "km"}
    text = " ".join([spec.question, spec.transfer, spec.unit, *spec.fields])
    units = re.findall(r"毫米|厘米|千米|米|(?:mm|cm|km|m)(?![a-zA-Z])", text)
    return len({scales.get(unit, unit) for unit in units}) <= 1


def verifier_for(spec):
    """只按题意和字段选择本地规则，不读取模型生成的标准算式。"""
    fields = tuple(re.split(r"[(（/]", name)[0].strip() for name in spec.fields)
    title = spec.name + " " + spec.question
    if "面积" in title and not _same_length_scale(spec):
        return "", None
    if re.search(r"长方形|矩形", title) and "面积" in title and fields in (("长", "宽"), ("长度", "宽度")):
        return "长方形面积", lambda a, b: a * b
    if (
        "圆" in title
        and "面积" in title
        and fields == ("半径",)
        and not re.search(r"半圆|扇形|圆环|圆柱|圆锥", title)
    ):
        return "圆面积", lambda r: math.pi * r * r
    if "三角形" in title and "面积" in title and fields in (("底", "高"), ("底边", "高")):
        return "三角形面积", lambda b, h: Fraction(b * h, 2)
    if fields == ("数量", "总价") and re.search(r"单价|平均", title):
        return "平均单价", lambda n, total: Fraction(total, n)
    if fields == ("电动势", "内阻", "外阻") and "电流" in title and spec.unit in ("A", "安培", "安"):
        # 异量纲、多个外阻等场景不能套用单外阻的算法。
        context = " ".join([spec.question, spec.transfer, *spec.fields])
        if re.search(r"并联|多个|两个|毫伏|千伏|千欧|兆欧|[mkMμ][VΩ]", context):
            return "", None
        return "闭合电路电流（V、Ω、A）", lambda e, r, load: Fraction(e, r + load)
    return "", None


def verify_result(spec, verifier, params, actual):
    label, solve = verifier
    if solve is None:
        return
    if label.endswith("面积") and any(value <= 0 for value in params):
        raise Invalid("计算面积时长度必须大于零。")
    if label.startswith("闭合电路") and (params[1] < 0 or params[2] <= 0):
        raise Invalid("内阻不能为负，外阻必须大于零。")
    try:
        expected = solve(*params)
    except ArithmeticError:
        raise Invalid(f"{label}在参数 {params} 下无定义，请检查参数约束。") from None
    if not same_value(spec, expected, actual):
        raise Invalid(f"标准算式与本地复算不符。请核对{label}在参数 {params} 下的计算。")


def _conditions(text):
    # 保留重复数字和物理量的单位，避免把两只相同的电阻合并成一只。
    s = unicodedata.normalize("NFKC", text).replace("−", "-").replace("$", "")
    units = r"千米|厘米|毫米|米|毫秒|秒|分钟|小时|毫安|安培|伏特|欧姆|千克|克|字节|[kKmMμ]?[ΩAV]|[kcm]?m(?:/s)?|[mun]?s|[kMGT]?B|kg|g|%"
    values = re.findall(r"([+-]?\d+(?:\.\d+)?(?:/\d+)?)\s*(" + units + r")?", s)
    return Counter(values)


def check_source(family, params, stem):
    """对模型匹配和带题号提交执行相同的检查，不能依赖前端确认。"""
    rendered = family.prompt(params)
    if len(stem) > 2400 or _conditions(stem) != _conditions(rendered):
        raise Invalid("原题与匹配题的数字或单位不一致，请核对完整条件，或改用独立练习。")
    for term in (
        "并联",
        "串联",
        "短路",
        "开路",
        "至少",
        "至多",
        "不超过",
        "不低于",
        "不放回",
        "平移",
        "挖掉",
        "剩余",
        "无放回",
        "有放回",
    ):
        if (term in stem) != (term in rendered):
            raise Invalid(f"匹配题未能保留原题的「{term}」条件，请改用独立练习。")
