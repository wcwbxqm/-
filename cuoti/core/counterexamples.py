"""数值题的可执行解法。第 0 个算式为标准模型，其余为待检验的错误假设。"""

from __future__ import annotations

import math
import re
import secrets
import unicodedata
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import product


class Invalid(ValueError):
    """可直接显示给学生的参数错误。"""


def number(raw):
    token = unicodedata.normalize("NFKC", str(raw)).strip().replace("−", "-")
    if len(token) > 30 or not re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]+|/[0-9]+)?|\.[0-9]+)", token):
        raise Invalid("请填一个数，例如 24、-2 或 3/5，不用写单位。")
    try:
        return F(token)
    except ZeroDivisionError:
        raise Invalid("分母不能是零。") from None


@dataclass(frozen=True)
class Family:
    name: str
    subject: str
    kp: str
    unit: str
    fields: tuple
    default: tuple
    pools: tuple
    valid: Callable
    question: str
    transfer: str
    explain: str
    rules: tuple
    solve: Callable
    constraint: str
    approx: bool = False
    tolerance: float = 1e-4
    enabled: bool = True
    verification: str = ""

    def check(self, x):
        if (
            not isinstance(x, (list, tuple))
            or len(x) != len(self.default)
            or any(type(v) is not int or abs(v) > 100000 for v in x)
            or not self.valid(*x)
        ):
            raise Invalid(self.constraint)
        return tuple(x)

    def predict(self, x):
        values = tuple(self.solve(*x))
        if self.approx:
            return tuple(float(y) for y in values)
        return tuple(F(y) for y in values)

    def prompt(self, x, fresh=False):
        return (self.transfer if fresh else self.question).format(*x).replace("+ -", "− ")

    def correction(self, x):
        return self.explain.format(*x) + " = " + display_value(self.predict(x)[0]) + " " + self.unit


def is_integral(value) -> bool:
    if isinstance(value, F):
        return value.denominator == 1
    return abs(float(value) - round(float(value))) <= 1e-9


def same_value(family, predicted, observed) -> bool:
    """精确题型按分数比较；近似题型允许小数误差。"""
    if not getattr(family, "approx", False):
        return predicted == observed
    left, right = float(predicted), float(observed)
    return abs(left - right) <= max(
        float(getattr(family, "tolerance", 1e-4)), 1e-4 * max(abs(left), abs(right))
    )


def display_value(value) -> str:
    if isinstance(value, float):
        return f"{value:.6g}"
    return str(value)


FAMILIES = {
    "array": Family(
        "顺序表删除",
        "数据结构",
        "cs_ds_array",
        "字节",
        ("表长", "删除位置", "每个元素的字节数"),
        (1000, 1, 4),
        ((6, 8, 9, 12, 16, 20, 32), (1, 2, 3, 4, 5, 7, 9), (1, 2, 4, 8, 16)),
        lambda n, i, w: 2 <= n <= 100000 and 1 <= i <= n and 1 <= w <= 64,
        "顺序表有 {0} 个元素，每个占 {2} 字节。删除第 {1} 个元素后保持原顺序，从 1 开始计数。需要向前搬移多少字节？",
        "一段连续内存里有 {0} 条记录，每条 {2} 字节。第 {1} 条作废，后面的记录按原顺序紧凑前移。移动的数据共多少字节？",
        "只有被删位置之后的元素前移。从第 {1} 个位置往后算，移动量为 ({0} − {1}) × {2}",
        (
            "只移动后面的元素",
            "把整张表都算进搬移量",
            "把被删除的元素也算进去了",
            "只数元素，忘记换算成字节",
            "按删除第一个元素计算",
            "数了被删位置前面的元素",
        ),
        lambda n, i, w: ((n - i) * w, n * w, (n - i + 1) * w, n - i, (n - 1) * w, (i - 1) * w),
        "表长应为 2 至 100000，删除位置从 1 到表长，每个元素占 1 至 64 字节。",
    ),
    "queue": Family(
        "循环队列长度",
        "数据结构",
        "cs_ds_queue",
        "个",
        ("容量", "队头 front", "下一空位 rear"),
        (10, 5, 8),
        ((6, 8, 10, 12, 16), (0, 1, 3, 5, 7, 9, 11), (0, 1, 2, 4, 6, 8, 10)),
        lambda n, f, r: 3 <= n <= 10000 and 0 <= f < n and 0 <= r < n,
        "循环队列有 {0} 个位置，留一格判满。front = {1} 指向队头，rear = {2} 指向下一个空位。队中有几个元素？",
        "环形日志有 {0} 个槽，始终留一个空槽。下一个要读的槽是 {1}，下一个要写的槽是 {2}。有几条未读记录？",
        "从队头沿下标递增方向走到下一空位，跨过末尾时回到 0。长度为 ({2} − {1} + {0}) mod {0}",
        ("按容量取模", "直接相减，漏掉回绕", "把两个指针的绝对距离当作长度", "把下一空位也计入了队列"),
        lambda n, f, r: ((r - f) % n, r - f, abs(r - f), (r - f) % n + 1),
        "容量为 3 至 10000，两个下标均从 0 开始且小于容量。",
    ),
    "pipeline": Family(
        "流水线耗时",
        "计算机组成原理",
        "cs_co_pipeline",
        "ns",
        ("段数", "指令数", "周期时长（ns）"),
        (5, 100, 1),
        ((3, 4, 5, 6, 8), (5, 8, 10, 12, 16, 20, 50), (1, 2, 3, 4, 5)),
        lambda k, n, t: 2 <= k <= 64 and 1 <= n <= 100000 and 1 <= t <= 1000,
        "一条 {0} 段流水线从空闲开始，每段用 1 个周期，每周期 {2} ns。无停顿地执行 {1} 条指令，总耗时多少 ns？",
        "芯片有 {0} 级串联处理单元，每级用 {2} ns，流水工作。连续送入 {1} 组数据，从第一组进入到最后一组输出共多少 ns？",
        "首条指令走完 {0} 段，余下每条再用 1 个周期。耗时为 ({0} + {1} − 1) × {2}",
        (
            "首条填满，后续逐条完成",
            "按串行执行计算",
            "遗漏流水线填充时间",
            "首条指令重复计时",
            "把周期数当作时间",
        ),
        lambda k, n, t: ((k + n - 1) * t, k * n * t, n * t, (k + n) * t, k + n - 1),
        "段数为 2 至 64，指令数为 1 至 100000，周期为 1 至 1000 ns。",
    ),
    "cache": Family(
        "Cache 行号",
        "计算机组成原理",
        "cs_co_memory",
        "号",
        ("行数", "每块字节数", "字节地址（十进制）"),
        (4, 16, 42),
        ((2, 4, 8, 16), (4, 8, 16, 32), (10, 22, 35, 42, 77, 91, 133, 165, 202, 271)),
        lambda l, b, a: l in (2, 4, 8, 16, 32, 64) and b in (2, 4, 8, 16, 32, 64, 128) and 0 <= a <= 100000,
        "直接映射 Cache 有 {0} 行，块大小为 {1} 字节。十进制字节地址 {2} 会映射到哪一行？行号从 0 开始。",
        "每 {1} 个连续字节组成一块，按块号依次轮流放到 {0} 个槽中。块 0 在槽 0。第 {2} 号字节位于几号槽？",
        "先将地址整除块大小，再用块号对行数取余。行号为 ⌊{2} / {1}⌋ mod {0}",
        (
            "按块号对行数取余",
            "把主存块号直接当行号",
            "把块内偏移当行号",
            "直接用字节地址对行数取余",
            "把标记当行号",
        ),
        lambda l, b, a: (a // b % l, a // b, a % b, a % l, a // (l * b)),
        "行数为 2 至 64，块大小为 2 至 128，二者均取 2 的整数次幂。地址为 0 至 100000。",
    ),
    "tlb": Family(
        "TLB 平均访存时间",
        "操作系统",
        "cs_os_memory",
        "ns",
        ("命中率（%）", "查 TLB（ns）", "访问内存（ns）"),
        (90, 10, 100),
        ((50, 60, 75, 80, 90, 95), (5, 10, 15, 20), (60, 80, 100, 120, 160, 200)),
        lambda h, t, m: 0 <= h <= 100 and 1 <= t <= 1000 and 1 <= m <= 10000,
        "TLB 命中率 {0}%，查 TLB 需 {1} ns，访存一次需 {2} ns。串行访问，未命中多查一次页表，无缺页。平均耗时多少 ns？",
        "每次请求固定花 {1} ns 查快表，再花 {2} ns 读取数据。每 100 次有 {0} 次命中，余下每次再多读一次内存。平均每次耗时多少 ns？",
        "每次都要查快表并读取数据，额外查页表只发生在未命中时。平均耗时为 {1} + {2} + (1 − {0}%) × {2}",
        (
            "按未命中比例加一次访存",
            "遗漏快表查询时间",
            "忽略未命中额外开销",
            "把命中率当成未命中率",
            "把每次访问都当成未命中",
        ),
        lambda h, t, m: (
            t + m + F((100 - h) * m, 100),
            m + F((100 - h) * m, 100),
            t + m,
            t + m + F(h * m, 100),
            t + 2 * m,
        ),
        "命中率填 0 至 100 的整数，快表和内存访问时间为正整数，分别不超过 1000 和 10000 ns。",
    ),
    "ipv4": Family(
        "IPv4 可用主机数",
        "计算机网络",
        "cs_cn_ip",
        "个",
        ("子网前缀长度",),
        (26,),
        (tuple(range(16, 31)),),
        lambda p: 16 <= p <= 30,
        "普通 IPv4 局域网的子网前缀为 /{0}。除去网络地址和广播地址，最多能分配多少个主机地址？",
        "实验室使用一个 /{0} 的 IPv4 子网。网络地址和广播地址保留，其余地址全部用于设备，最多能接入多少台设备？",
        "IPv4 有 32 位，扣除网络地址和广播地址。主机数为 2^(32 − {0}) − 2",
        (
            "扣除两个保留地址",
            "将地址总量当可用数量",
            "只扣除了一个保留地址",
            "固定按 /24 子网计算",
            "将主机位数当作地址数",
        ),
        lambda p: (2 ** (32 - p) - 2, 2 ** (32 - p), 2 ** (32 - p) - 1, 254, 32 - p),
        "本题型仅讨论 /16 至 /30 的普通 IPv4 子网。",
    ),
    "axis": Family(
        "抛物线对称轴",
        "数学",
        "shu_dingshi",
        "",
        ("二次项系数 a", "一次项系数 b", "常数项 c"),
        (2, -8, 3),
        ((1, 2, 3, 4, -1, -2), (-12, -8, -6, -4, 2, 4, 6, 12), (-3, 0, 1, 3, 5, 7)),
        lambda a, b, c: a != 0 and max(abs(a), abs(b), abs(c)) <= 1000,
        "函数 y = {0}x² + {1}x + {2} 的顶点横坐标是多少？",
        "抛物线的高度为 h(t) = {0}t² + {1}t + {2}。在全体实数上，取得极值时 t 等于多少？",
        "对称轴只取决于二次项和一次项的系数。横坐标为 −b / (2a) = −({1}) / (2 × {0})",
        (
            "用 −b / (2a)",
            "漏掉二次项系数 a",
            "漏掉负号",
            "漏掉分母的 2",
            "只给一次项系数变号",
            "把纵截距当横坐标",
        ),
        lambda a, b, c: (F(-b, 2 * a), F(-b, 2), F(b, 2 * a), F(-b, a), -b, c),
        "系数请填绝对值不超过 1000 的整数，二次项系数不能为零。",
    ),
    "ohm": Family(
        "闭合电路电流",
        "物理",
        "wl_oum",
        "A",
        ("电动势（V）", "内阻（Ω）", "外阻（Ω）"),
        (6, 1, 5),
        ((6, 8, 10, 12, 18, 24, 36), (1, 2, 3, 4), (3, 4, 5, 6, 8, 10)),
        lambda e, r, load: 1 <= e <= 1000 and 1 <= r < load <= 1000,
        "电源电动势 {0} V，内阻 {1} Ω，接一个 {2} Ω 的定值电阻。闭合后电流是多少 A？",
        "用一块电池给电阻丝供电。电池开路电压 {0} V，内阻 {1} Ω，电阻丝阻值 {2} Ω，导线电阻忽略。电流表读数是多少 A？",
        "电源内阻和外阻串联。电流为 {0} / ({1} + {2})",
        ("使用回路总电阻", "忽略电源内阻", "只计电源内阻", "将串联电阻相减", "算成了外电阻两端电压"),
        lambda e, r, load: (F(e, r + load), F(e, load), F(e, r), F(e, load - r), F(e * load, r + load)),
        "请填 1 至 1000 的整数，本题型要求外阻大于内阻。",
    ),
}


def _compatible(key, stem, match):
    """只在题干符合内置算法的前提时提供对应小问。"""
    if key == "ohm":
        # 只处理一只外阻。额外支路、第二只电阻和单位转换都超出模型。
        if len(re.findall(r"ω", stem)) != 2 or re.search(
            r"并联|串联|混联|短路|开路|另一|[两二三四\d]+[个只组串]|电阻[甲乙ab]|[+×*/]", stem
        ):
            return False
        return bool(
            re.fullmatch(
                r"(?:的)?(?:定值)?(?:电阻|负载)?[。:；;]?(?:闭合后)?(?:求|计算|问)?(?:电源|电路中|回路)?"
                r"(?:总)?电流(?:和路端电压|与路端电压)?(?:是|为|有)?(?:多少|多大)?a?[。?]?",
                stem[match.end() :],
            )
        )
    incompatible = {
        "array": r"从0开始|下标从0|不保[持留]原顺序|无需保持|删除第\d+(?:到|至|~|-)",
        "queue": r"已满时|队列已满|rear指向队尾元素|front指向队头前",
        "pipeline": r"发生停顿|每隔|有冒险|有停顿|停顿\d|额外周期",
        "cache": r"组相联|全相联|按字编址|行号从1|从1开始编号",
        "tlb": r"并行访问|与内存并行|[二两多234]级页表|发生缺页|缺页率",
        "ipv4": r"点对点|保留\d+个|扣除网关|预留|可用主机地址范围",
        "axis": r"平移|翻折|旋转|对称变换|再向|[上下左右]移",
    }
    if re.search(incompatible[key], stem):
        return False
    if key == "axis":
        return not re.match(r"[+*/^−-]", stem[match.end() :]) and stem.count("y=") == 1
    return True


def from_question(q):
    """只识别能从原文提取完整条件的子问题。原题的其他小问不参与评分。"""
    s = re.sub(r"[\s${}\\,，、]", "", unicodedata.normalize("NFKC", q["stem"])).lower().replace("−", "-")
    patterns = {
        "array": r"(?:顺序表(?:中)?(?:的)?(?:长度为|长为|有|共含|含有|长)|长度(?:为|是)?)(\d+)(?:个元素|的?顺序表).{0,12}?占(?:用)?(\d+)字节.{0,10}?删(?:除|去)第(\d+)个",
        "queue": r"循环队列.{0,10}?(?:maxsize=|有|容量为|长度为)(\d+).{0,16}?front=(\d+).{0,8}?rear=(\d+).{0,6}?指向下一个(?:入队|空位)",
        "pipeline": r"(\d+)段流水线.{0,22}?周期(?:为)?(\d+)ns(?=.{0,22}?无(?:冒险|停顿)).{0,12}?执行(\d+)条",
        "cache": r"直接映射cache有(\d+)行(?:每块|块大小为)(\d+)字节.{0,10}?地址(?:为)?(0x[\da-f]+|\d+)",
        "tlb": r"tlb命中率(\d+)%(?:查)?tlb(?:访问|需)(\d+)ns(?:内存访问|访存一次需)(\d+)ns.{0,18}?(?:访问一次|多查一次)页表",
        "ipv4": r"/(\d{2})(?!\d)[^/]{0,32}(?:可用主机(?!地址范围)|多少个主机地址)",
        "axis": r"y=([+-]?\d*)x(?:\^2|2)([+-]\d*)x([+-]\d+)(?![\d.x])",
        "ohm": r"电动势(\d+)v内阻(\d+)ω(?:外接|接一个)(\d+)ω",
    }
    for key, pattern in patterns.items():
        family = FAMILIES[key]
        if q["subject"] != family.subject or (key == "array" and "顺序表" not in s):
            continue
        m = re.search(pattern, s)
        if not m or not _compatible(key, s, m):
            continue
        values = list(m.groups())
        if key in ("array", "pipeline"):
            values[1], values[2] = values[2], values[1]
        if key == "axis":
            values[:2] = [v + "1" if v in ("", "-", "+") else v for v in values[:2]]
        try:
            x = tuple(int(v, 16 if v.startswith("0x") else 10) for v in values)
            return {"topic": key, "params": family.check(x), "qid": q["id"]}
        except ValueError:
            continue
    return None


def matching(family, history):
    """保留能精确复现每次作答的规则。空集表示现有候选无法解释。"""
    possible = set(range(len(family.rules)))
    for h in history:
        predictions = family.predict(h["params"])
        possible = {j for j in possible if same_value(family, predictions[j], number(h["answer"]))}
    return sorted(possible)


def _prediction(family, x):
    # 相邻值及多参数组合未必在草案的抽样范围内。
    try:
        family.check(x)
        return family.predict(x)
    except (Invalid, ArithmeticError):
        return None


def candidates(family, x):
    """搜索只变一个条件的题目，包含边界点和相邻整数。"""
    for j, pool in enumerate(family.pools):
        for v in sorted({*pool, x[j] - 1, x[j] + 1, 0, x[0] - 1, x[0]}):
            y = (*x[:j], v, *x[j + 1 :])
            if v != x[j] and _prediction(family, y) is not None:
                yield y


def entropy(seq):
    counts = Counter(seq)
    return sum(n / len(seq) * math.log2(len(seq) / n) for n in counts.values())


def _answer_groups(family, values):
    if not family.approx:
        return values
    groups = []
    for value in values:
        groups.append(next((v for v in groups if same_value(family, v, value)), value))
    return groups


def select_probe(family, history):
    """等先验、确定性答题规则下，信息增益等于预测答案分组的熵。"""
    origin = tuple(history[0]["params"])
    seen = {tuple(h["params"]) for h in history}
    live = matching(family, history)
    # 即使首答错了，也与标准算法比较，允许学生自行纠正。
    rivals = sorted(set(live) | {0}) if set(live) - {0} else list(range(len(family.rules)))

    def rank(y):
        pred = family.predict(y)
        distinct = all(not same_value(family, pred[j], pred[0]) for j in rivals if j)
        gain = entropy(_answer_groups(family, [pred[j] for j in rivals]))
        distance = sum(abs(a - b) for a, b in zip(origin, y))
        return (round(gain, 10), distinct, is_integral(pred[0]), -distance)

    options = [y for y in candidates(family, origin) if y not in seen]
    return max(options, key=rank) if options else None


def simple_example(family, j, initial):
    """自动寻找易于手算的反例，优先选标准结果为零的边界。"""
    seen = {tuple(h["params"]) for h in initial}
    best = None
    pools = [sorted(set(p) | {0, 1, 2, 3}) for p in family.pools]
    if math.prod(map(len, pools)) > 60000:
        pools = family.pools
    for x in product(*pools):
        if x in seen:
            continue
        pred = _prediction(family, x)
        if pred is None:
            continue
        a, b = pred[0], pred[j]
        if same_value(family, a, b):
            continue
        score = (not is_integral(a) or not is_integral(b), a != 0, abs(a) + abs(b), sum(abs(v) for v in x))
        if best is None or (score, x) < best:
            best = score, x
    if best is None:
        return None
    _, x = best
    return {
        "question": family.prompt(x),
        "solution": family.correction(x),
        "predicted": display_value(family.predict(x)[j]),
        "params": x,
    }


def transfer(family, history):
    """换场景、换参数，确保正确值与各错误规则不再碰巧相等。"""
    seen = {tuple(h["params"]) for h in history}
    initial = [h for h in history if h["stage"] in ("initial", "probe")]
    live = matching(family, initial)
    if len(live) == 1 and live[0]:
        mini = simple_example(family, live[0], initial)
        if mini:
            seen.add(mini["params"])
    old_values = {family.predict(x)[0] for x in seen}
    source = history[0]["params"]
    best = []
    score = None
    for x in product(*family.pools):
        if x in seen:
            continue
        pred = _prediction(family, x)
        if pred is None:
            continue
        if any(same_value(family, pred[0], wrong) for wrong in pred[1:]):
            continue
        rank = (
            is_integral(pred[0]),
            not any(same_value(family, pred[0], old) for old in old_values),
            sum(a != b for a, b in zip(x, source)),
            len(set(_answer_groups(family, pred))),
        )
        if score is None or rank > score:
            best, score = [], rank
        if rank == score:
            best.append(x)
    return secrets.choice(best) if best else None
