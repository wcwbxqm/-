"""个人复习校准。小样本回退，按时间切分，用后段对数损失决定是否采用。"""

import math
from itertools import product

from .config import BKT_GUESS, BKT_SLIP
from .db import get_preferences, retrievability


def loss(y, p):
    p = min(0.999, max(0.001, p))
    return -math.log(p if y else 1 - p)


def pick(rows, grid, base, predict):
    if len(rows) < 30 or len(set(r["correct"] for r in rows)) < 2:
        return base, False
    cut = int(len(rows) * 0.8)

    def cost(values, data):
        return sum(loss(row["correct"], predict(values, row)) for row in data) / len(data)

    best = min(grid, key=lambda v: cost(v, rows[:cut]))
    if cost(best, rows[cut:]) + 0.005 < cost(base, rows[cut:]):
        return best, True
    return base, False


def parameters(conn):
    rows = list(conn.execute("SELECT p,s,days,correct FROM evidence ORDER BY id DESC LIMIT 500"))[::-1]
    prefs = get_preferences(conn)
    # 观测概率 P(正确) = p (1-slip)+(1-p) guess，学习转移不参与本次预测。
    pair, bfit = pick(
        rows,
        product((0.05, 0.1, 0.15, 0.2), (0.1, 0.2, 0.3)),
        (BKT_SLIP, BKT_GUESS),
        lambda v, r: r["p"] * (1 - v[0]) + (1 - r["p"]) * v[1],
    )
    delayed = [r for r in rows if r["days"] >= 0.5]
    scale, sfit = pick(
        delayed, (0.65, 0.8, 1.0, 1.2, 1.4), 1.0, lambda v, r: retrievability(r["days"], v * r["s"])
    )
    return {
        "slip": pair[0],
        "guess": pair[1],
        "scale": scale,
        "n": len(rows),
        "delayed": len(delayed),
        "bkt_fitted": bfit,
        "memory_fitted": sfit,
        "target": prefs["retention"],
        "gate": prefs["gate"],
        "focus": prefs["focus"],
    }
