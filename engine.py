"""纯函数。所有输入的图均在数据层按科目筛过。"""

import math
import re
import unicodedata
from collections import Counter
from datetime import date, timedelta


def norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text).lower()).replace(
        "−", "-"
    )


def tokens(t):
    t = norm(t)
    return Counter(t[i : i + k] for k in (1, 2) for i in range(len(t) - k + 1))


def query(text, subject):
    t = norm(text)
    for pat, label in [
        (r"求导|导数|求.*[′\']", "求导 导数"),
        (
            r"\([^()]*x[^()]*\)\^?\d|(?:sin|cos|ln)\([^)]*x[^)]{1,}\)",
            "复合函数 链式法则",
        ),
        (r"极大值|极小值|驻点", "函数极值"),
        (r"lim|→", "函数极限"),
        (r"∫|积分", "积分"),
        (r"合力(?!矩).{0,12}(?:n|牛)|受力.{0,10}n", "牛顿第二定律"),
        (r"角加速度|合力矩", "转动定律"),
        (r"电容器", "电容与储能"),
        (r"解.*x.*=", "一元一次方程"),
    ]:
        physics = label in ("牛顿第二定律", "转动定律", "电容与储能")
        if subject == ("物理" if physics else "数学") and re.search(pat, t):
            t += label
    return t


def retrieve(text, graph):
    if not graph:
        return []
    t = query(text, next(iter(graph.values())).get("sub"))
    q = tokens(t)
    docs = {
        k: tokens(k + " " + g["keys"] + " " + g["question"]) for k, g in graph.items()
    }
    df = Counter(w for d in docs.values() for w in d)
    avg = sum(sum(d.values()) for d in docs.values()) / len(docs)
    idf = {w: math.log(1 + (len(docs) - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    def length(d):
        return math.sqrt(sum((v * idf.get(w, 1)) ** 2 for w, v in d.items())) or 1

    bm, cos, hit = {}, {}, {}
    for k, d in docs.items():
        common = d.keys() & q.keys()
        b = 1.5 * (0.25 + 0.75 * sum(d.values()) / avg)
        hit[k] = sorted(
            {x for x in [k, *graph[k]["keys"].split()] if norm(x) in t},
            key=lambda x: (-len(x), x),
        )
        bm[k] = sum(idf[w] * d[w] * 2.5 / (d[w] + b) for w in sorted(common))
        cos[k] = sum(d[w] * q[w] * idf[w] ** 2 for w in sorted(common)) / (
            length(d) * length(q)
        )
    # 先融合两个词法通道，再让邻居贡献有限的上下文证据。
    scores = Counter()
    for channel in (bm, cos):
        for i, k in enumerate(sorted(graph, key=channel.get, reverse=True)[:8], 1):
            if channel[k] > 0:
                scores[k] += 11 / (10 + i)
    direct = scores.copy()
    for k, s in direct.items():
        for p, w in graph[k]["parents"].items():
            scores[p] += 0.075 * w * s
            scores[k] += 0.04 * w * direct[p]
    for k in graph:
        scores[k] += min(1.6, sum(0.18 * len(w) for w in hit[k]))
        if norm(k) in t:
            scores[k] += 0.85
    out = []
    for k, s in scores.most_common(4):
        if s <= 0:
            continue
        confidence = min(
            0.98, 0.45 * cos[k] + 0.11 * s + 0.14 * bool(hit[k]) + 0.18 * (norm(k) in t)
        )
        out.append(
            {
                "name": k,
                "score": round(s, 3),
                "confidence": round(confidence, 2),
                "hits": hit[k],
                "bm25": round(bm[k], 3),
                "cosine": round(cos[k], 3),
            }
        )
    return out


def trace(k, graph):
    found = {}

    def visit(node, path, weight):
        g = graph[node]
        depth = len(path) - 1
        score = (
            0.60 * (1 - g["p"]) + 0.25 * min(g["errors"] / 3, 1) + 0.15 * weight
        ) * (0.88**depth)
        row = {
            "name": node,
            "path": path[::-1],
            "strength": round(weight, 3),
            "depth": depth,
            "score": round(score, 3),
            "p": round(g["p"], 3),
            "errors": g["errors"],
        }
        if node not in found or found[node]["score"] < row["score"]:
            found[node] = row
        if depth < 4:
            for parent, w in g["parents"].items():
                if parent not in path:
                    visit(parent, path + [parent], weight * w)

    visit(k, [k], 1.0)
    ranked = sorted(found.values(), key=lambda x: -x["score"])
    first = next((r for r in ranked if r["depth"] and r["p"] < 0.7), found[k])
    return {"chain": first["path"], "candidates": ranked}


def bkt(p, correct):
    # 正确似然分别为 1-slip 和 guess。仅答对后计入一次学习机会。
    a, b = (0.9, 0.2) if correct else (0.1, 0.8)
    post = p * a / (p * a + (1 - p) * b)
    return max(0.02, min(0.995, post + (1 - post) * 0.12 if correct else post))


def retention(item, day):
    elapsed = max(0, (day - date.fromisoformat(item["last"])).days)
    return 0.9 ** (elapsed / item["stability"])


def schedule(item, grade, day, mastery):
    r = retention(item, day)
    s = item["stability"]
    if grade == 0:
        s = max(0.4, s * 0.35)
    else:
        s = min(180, s * (1 + [0, 0.15, 0.80, 1.6][grade] * (1 + 2 * (1 - r))))
    # 基础薄弱时目标留存更高；遗忘时次日再做。
    target = 0.95 if mastery < 0.7 else 0.9
    interval = 1 if not grade else max(1, round(s * math.log(target) / math.log(0.9)))
    return round(s, 3), (day + timedelta(days=interval)).isoformat()


def priority(item, graph, day, focus):
    k = item["topic"]
    path = trace(k, graph)["chain"]
    gap = 1 - graph[path[0]]["p"] if len(path) > 1 else 0
    weakness = 1 - graph[k]["p"]
    forget = 1 - retention(item, day)
    return (
        (4 if item["kind"] == "错题" else 0)
        + weakness
        + forget
        + gap * (1 if focus == "先修补漏" else 0.35)
        + (forget if focus == "临期巩固" else 0)
    )


def split_questions(text):
    # 行首顶层编号。点号后不能紧跟数字，保护小数。小问括号不在匹配范围内。
    text = text.replace("\r", "").strip()
    pat = r"(?m)^[ \t]*(?:#{1,6}[ \t]*)?(?:第[ \t]*[一二三四五六七八九十\d]+[ \t]*题[：:、.]?|\d{1,3}(?:[.．](?!\d)|[、:：)）])|[一二三四五六七八九十]+、)[ \t]*"
    marks = list(re.finditer(pat, text))
    if marks:
        parts = [
            text[m.end() : marks[i + 1].start() if i + 1 < len(marks) else None]
            for i, m in enumerate(marks)
        ]
    else:
        parts = [text]
    result = []
    for part in parts:
        pair = re.split(
            r"(?:【(?:参考)?答案】|(?:参考)?答案\s*[:：])", part, maxsplit=1
        )
        if pair[0].strip():
            result.append(
                {
                    "text": pair[0].strip(),
                    "answer": pair[1].strip() if len(pair) > 1 else "",
                }
            )
    return result
