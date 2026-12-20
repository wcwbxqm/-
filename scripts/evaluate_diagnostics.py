"""对确定性模拟作答比较两种选题方式。只评估候选规则的可区分性。"""

import json
import random
import sys
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cuoti.core.counterexamples import FAMILIES, candidates, matching, select_probe

# 独立设置起始参数，不复用内置题号。IPv4 前缀取支持范围内全部可用值。
TEST_VALUES = {
    "array": ((5, 7, 11, 15, 21, 99), (1, 2, 3, 5, 7, 11), (1, 2, 4, 8)),
    "queue": ((5, 7, 9, 11, 15), range(15), range(15)),
    "cache": ((2, 4, 8, 16), (4, 8, 16, 32), range(0, 160, 3)),
    "pipeline": ((2, 3, 5, 7), (1, 3, 7, 9, 13, 55), (1, 2, 3)),
    "tlb": ((25, 50, 60, 85, 95, 100), (4, 10, 12, 15), (40, 60, 80, 140)),
    "ipv4": (tuple(p for p in range(16, 31) if p not in (24, 26)),),
    "axis": ((-3, -2, 1, 2, 3), (-10, -6, -2, 0, 2, 6, 10), (-2, 1, 2, 4)),
    "ohm": ((5, 9, 15, 20), (1, 2, 3, 5), (2, 4, 6, 9, 12)),
}


def evaluate(seed=2026, per_family=40):
    rng = random.Random(seed)
    total = ambiguous = targeted = second = lucky = exposed = 0
    expected = 0.0
    by_topic = {}
    for key, f in FAMILIES.items():
        params = [x for x in product(*TEST_VALUES[key]) if f.valid(*x) and x != f.default]
        initial = rng.sample(params, min(per_family, len(params)))
        n = found = 0
        for x in initial:
            for j, value in enumerate(f.predict(x)):
                total += 1
                h = [{"params": x, "answer": str(value)}]
                fits = matching(f, h)
                if len(fits) == 1:
                    continue
                ambiguous += 1
                n += 1
                # 同一候选空间上对均匀随机的首道对照题精确求期望，避免随机抽一次引入波动。
                outcomes = [f.predict(y) for y in candidates(f, x)]
                expected += sum(sum(p[i] == p[j] for i in fits) == 1 for p in outcomes) / len(outcomes)
                y = select_probe(f, h)
                pred = f.predict(y)
                if j and 0 in fits:
                    lucky += 1
                    exposed += int(pred[j] != pred[0])
                h.append({"params": y, "answer": str(pred[j])})
                if matching(f, h) == [j]:
                    targeted += 1
                    found += 1
                else:
                    z = select_probe(f, h)
                    if z:
                        h.append({"params": z, "answer": str(f.predict(z)[j])})
                second += int(matching(f, h) == [j])
        by_topic[f.name] = {"ambiguous": n, "resolved_by_one": found}
    return {
        "seed": seed,
        "max_items_per_family": per_family,
        "model_cases": total,
        "ambiguous_first_answers": ambiguous,
        "random_one_change_expected_rate": round(expected / ambiguous, 5),
        "active_one_change": targeted,
        "active_one_change_rate": round(targeted / ambiguous, 5),
        "active_up_to_two": second,
        "initially_correct_wrong_rules": lucky,
        "exposed_by_first_probe": exposed,
        "by_topic": by_topic,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
