# -*- coding: utf-8 -*-
"""生成最终答辩报告（Markdown + Word）。

同一份内容渲染两种格式，保证文档与原型中的数字一致。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
ASSETS = DOCS / "assets"

with open(ROOT / "data" / "results.json", encoding="utf-8") as fh:
    RESULTS = json.load(fh)

T = RESULTS["trace"]
R = RESULTS["retrieval"]
S = RESULTS["scheduling"]["policies"]


def pct(x: float, d: int = 1) -> str:
    return f"{x * 100 + 1e-9:.{d}f}%"


# ---------------------------------------------------------------- 内容
BLOCKS: list[tuple] = []
B = BLOCKS.append

B(("cover", "错题溯源", "基于本地 OCR、知识点检索与先修图排期的错题复习原型", "最终答辩报告"))
B(("cover_meta", [
    ("课程名称", "AI 智能应用实践"),
    ("项目类型", "小组实践项目（3 人）"),
    ("报告版本", "v1.0（最终）"),
    ("完成日期", "2026 年 12 月"),
]))
B(("pagebreak",))

B(("h1", "摘要"))
B(("p", "本项目面向中学与大学基础理科错题复习场景，把「拍照—识别—理解—溯源—排期」串成一条可执行的数据闭环，"
        "将传统只负责记录错题的错题本，升级为能够解释错因、定位薄弱先修、并按遗忘规律安排复习的复习原型。"
        "当前阶段完成了一套可本地运行的原型系统：以 119 个知识点、160 条先修边构成知识图谱，覆盖数学、物理与计算机408；以 BGE 与字符 n-gram 双路向量（模型缺失时仅哈希）、BM25 与图扩展三路混合检索完成知识点召回；"
        "以噪声与门（noisy-AND）模型结合贝叶斯知识追踪（BKT）给出可解释的根因链；以 FSRS-4.5 记忆通道与掌握度通道、前置门控共同生成每日复习队列；"
        "并支持周诊断报告的自动生成。系统在无 GPU、无外网、无大模型 Key 的条件下也能完整演示，可选模型只负责结构化理解与生成。"
        f"在 {T['samples']} 例模拟学生数据上，根因溯源 Top-1 为 {pct(T['top1'])}、Top-3 为 {pct(T['top3'])}；"
        f"在 {R['queries']} 条固定查询上，知识点检索 Recall@5 为 {pct(R['recall_at_5'])}；"
        f"90 天排期模拟中，双通道策略的复习量约为固定间隔策略的 {S['dual']['reviews']/S['fixed']['reviews']*100:.0f}%，"
        f"最终掌握度达到 {pct(S['dual']['final_mastery'])}，先修违规率由纯 FSRS 的 {pct(S['fsrs']['gate_violation_rate'], 2)} 降至 {pct(S['dual']['gate_violation_rate'], 2)}。"))
B(("p", "关键词：错题本；OCR 文本理解；知识图谱；混合检索；贝叶斯知识追踪；间隔重复"))
B(("pagebreak",))

B(("h1", "一、项目概述"))
B(("h2", "1.1 背景与问题"))
B(("p", "错题本是中学阶段最高频的学习工具之一，但它的价值长期停留在「把题存下来」：题目、知识点与错误原因之间没有结构化关联，"
        "复习时只能凭感觉翻看，同类错误反复出现。结合前期调研与开题汇报，我们把痛点归纳为三条："))
B(("ul", [
    "记录缺关联：错题以图片或截图形式散落，无法按知识点检索，也难以回答「这道题到底错在哪个概念」。",
    "复习缺依据：复习以重复刷题为主，没有根据掌握度与遗忘程度区分优先级，时间被平均分配。",
    "理科多模态：数学、物理题目同时包含文字、公式、图表与手写推导，单一文本 OCR 很难完整恢复题意。",
]))
B(("p", "现有产品大致分为三类：搜题类工具强在「找到答案」，但不沉淀个人的知识缺陷；记忆卡类工具（如 Anki）强在间隔重复，但卡片需要手工制作，"
        "且不理解知识点之间的先修关系；通用笔记工具灵活，却几乎没有自动化能力。三者的共同缺口，正是「从错题到行动」的自动闭环。"
        "本项目不追求替代搜题，而是补上「解释—溯源—排期」这一段。"))
B(("p", "在教学目标上，系统对齐《义务教育数学课程标准（2022 年版）》与《普通高中数学课程标准（2017 年版 2020 年修订）》"
        "对「知识结构化」「重视过程性评价」的要求[1][2]：不是多做题，而是让学生看见自己的知识结构缺在哪一环。"))

B(("h2", "1.2 中期目标"))
B(("p", "开题时给出的中期预期是三项可演示成果：① 多模态错题采集与识别 Demo；② 基于知识图谱与混合检索的可解释溯源链；"
        "③ 按遗忘曲线动态排期的个性化复习计划与诊断报告。当前阶段我们将其进一步拆成四个可验收问题："))
B(("ul", [
    "一条错题照片能否在 5 秒内变成包含题干、公式、知识点、错因与难度的结构化记录？",
    "系统能否沿着先修关系指出「真正的根因」，并给出可读的推理链，而不是只报一个知识点？",
    "复习队列能否同时考虑「快忘了」与「没掌握」，并在先修未达标时主动拦截？",
    "在没有 GPU、没有网络、没有大模型额度的答辩电脑上，以上流程能否稳定复现？",
]))

B(("h2", "1.3 完成情况"))
B(("table", ["预期成果", "中期实现", "验证方式"], [
    ["多模态错题采集与识别 Demo（含公式）", "图片上传/演示样例、图像质检、OCR 与公式识别适配器、人工校正、结构化入库", "演示图走通「质检→识别→理解→入库」，输出合法 JSON"],
    ["基于知识图谱与 LightRAG 的可解释溯源链", "119 节点/160 边先修 DAG；向量+BM25+图扩展三路检索；noisy-AND 根因打分 + 两阶段补漏链", "Q001 复现「因式分解→配方法→二次函数→顶点式→综合」链；合成模拟评测"],
    ["按遗忘曲线排期的计划与诊断报告", "数学、物理、计算机408 各 4 个、共 12 个复习任务的分科清单（可重规划、带完成进度）；周诊断报告与 Markdown 导出", "复习评分实时更新间隔；报告一键生成"],
    ["（额外）可复现离线评测", "溯源恢复率、检索召回、90 天排期模拟、置信度校准", "data/results.json 与评测页面"],
], [5.0, 7.2, 4.2]))
B(("p", "截至中期，三项预期成果均已有可运行实现，并额外完成了离线评测与可视化前端。系统当前为单用户演示版，"
        "数据库结构已预留 user_id 字段，多用户与教师端列入下一阶段。"))

B(("h2", "1.4 主要工作与创新点"))
B(("p", "本文的工作可以概括为「一个闭环、两个模型、三项工程化取舍」："))
B(("ul", [
    "闭环：把采集、理解、知识关联、排期、报告串成一条有状态的数据流，复习结果会回写掌握度并影响下一次排期。",
    "溯源模型：把先修关系视为噪声与门约束，先定位「主导缺陷」，再沿强依赖边扩展为「补漏起点」，兼顾统计合理性与教学可执行性。",
    "排期模型：记忆通道（FSRS-4.5）与掌握通道（BKT）分别打分，再由前置门控决定「先补哪一级」，避免在未达标的先修上反复刷题。",
    "工程取舍一：理解层双引擎（LLM + 离线规则），无 Key 自动降级，保证演示不依赖外部服务。",
    "工程取舍二：检索层使用本地 BGE 小模型与字符 n-gram 哈希双路（约 92 MB，CPU 可跑；模型缺失时仅哈希），再与 BM25、图扩展做 RRF，仍保留替换更大模型的接口。",
    "工程取舍三：图像/文本采集坚持「原图保留 + 置信度 + 人工校正」，把识别不确定性显式暴露给用户，而不是假装 100% 准确。",
]))

B(("pagebreak",))
B(("h1", "二、系统总体设计"))
B(("h2", "2.1 设计原则"))
B(("p", "中期版本在架构上坚持四条原则。第一，可解释：每一个诊断结论都要能展开为「哪条边、哪个掌握度、哪次作答」；"
        "第二，可降级：大模型、OCR、图数据库任一环节不可用时，系统仍能给出可用结果；第三，可复现：评测脚本、随机种子、参数全部落在仓库里；"
        "第四，可扩展：外部服务都通过适配器隔离，便于从 SQLite 迁移到 Neo4j、从本地文件迁移到对象存储。"))
B(("p", "因此，我们没有把中期版本做成「堆满依赖的 Demo」，而是选择 Python 标准库 + numpy/Pillow + 原生前端的组合："
        "HTTP 服务基于 http.server，存储基于 SQLite，检索与排期全部在进程内完成。这样一台普通笔记本即可运行，"
        "也便于在答辩现场排查问题。代码规模约 5700 行，其中后端约 3600 行、前端约 2000 行。"))

B(("h2", "2.2 总体架构"))
B(("p", "系统分为输入、理解、知识、输出四层（图 1）。输入层负责把一张照片变成带置信度的文本与公式；理解层负责题意理解、知识点抽取与错因分类；"
        "知识层维护先修图谱、向量/关键词索引与融合检索；输出层完成溯源、诊断、排期与回写。输出层的复习结果会作为新证据回到输入层，形成闭环。"))
B(("img", str(ASSETS / "architecture.png"), "图 1  系统总体架构（四层 + 反馈回路）", 16.0))

B(("p", "一次完整的请求如下：前端上传图片、导入文件或粘贴题干 → 后端做图像质检，读取 OCR/公式结果（本地有 PaddleOCR 权重时用 PaddleOCR + LaTeX-OCR，"
        "默认用 RapidOCR（PP-OCR ONNX）直接识别，PaddleOCR 作为可选适配器）→ 三路检索召回候选知识点 → LLM 或离线引擎输出结构化错题 → 保存时生成溯源链；仅当题目类型为「错题」时下调相关知识点掌握度，普通题与例题只入题库 → "
        "复习队列按新状态重排。全流程无阻塞式外部依赖。"))

B(("h2", "2.3 数据模型"))
B(("p", "数据库共 7 张核心表。知识点与先修边分离存储，便于按学科增量维护；掌握度按「用户 × 知识点」存储，记忆参数与掌握概率放在同一行；"
        "复习日志与溯源结果独立成表，保证可审计、可回放。"))
B(("table", ["表", "关键字段", "作用"], [
    ["knowledge_points", "id, name, subject, stage, chapter, aliases, description, embedding", "知识点本体与检索语料"],
    ["kp_edges", "src, dst, weight", "先修依赖边，weight∈(0,1]"],
    ["questions", "stem, formulas, kp_primary, kp_tags, error_type, error_cause, question_type, difficulty, embedding", "结构化题目（错题/普通题/例题）"],
    ["mastery", "p_mastery, stability, difficulty, last_review, next_review, reps, lapses", "BKT 掌握度 + FSRS 记忆状态"],
    ["reviews", "ts, grade, correct, r_before, interval_days", "复习日志，用于趋势与校准"],
    ["traces", "target_kp, root_cause, chain, confidence", "溯源结果快照"],
    ["reports", "week, payload", "周诊断报告"],
], [3.6, 8.6, 4.2]))

B(("h2", "2.4 技术选型"))
B(("table", ["环节", "中期方案", "备选/后续", "选择依据"], [
    ["后端", "Python 标准库 http.server + SQLite", "FastAPI + PostgreSQL", "零安装、单文件启动，便于答辩环境复现"],
    ["理解", "OpenAI 兼容 Chat Completions + 离线规则引擎", "本地 Qwen / GLM", "接口统一，无 Key 可降级"],
    ["OCR", "RapidOCR（PP-OCR ONNX）本地识别；PaddleOCR 可选", "TrOCR、Nougat、多模态大模型", "CPU 可跑，公式需专门模型"],
    ["检索", "BGE+哈希双路（缺失回退哈希） + BM25 + 图扩展 + RRF", "bge-m3 + Milvus + LightRAG", "CPU 可跑，接口可替换"],
    ["图谱", "SQLite 邻接表 + 进程内 DAG 算法", "Neo4j 社区版", "当前规模（119 节点）无需图数据库"],
    ["排期", "FSRS-4.5 + BKT + 前置门控", "SM-2、半衰期回归", "FSRS 开源、参数透明，BKT 可解释"],
    ["前端", "原生 HTML/CSS/JS + SVG", "React + ECharts", "无构建、单页、可离线"],
], [2.6, 6.2, 4.2, 4.0]))
B(("p", "需要说明的是，开题时计划的 Neo4j 与 LightRAG 在中期版本中以「同构实现」替代：图谱算法与混合检索逻辑保持一致，"
        "只是存储与调度换成了更适合单机演示的组件。接口层已按 LightRAG 的 dual-level retrieval 思路组织，后续替换成本较低。"))

B(("pagebreak",))
B(("h1", "三、关键技术实现"))

B(("h2", "3.1 图像/文本采集：先保证「可校正」，再追求「识别准」"))
B(("p", "真实错题照片的难点不在印刷体，而在手写推导、公式与图形混排。开题方案是 PaddleOCR 提取文本、LaTeX-OCR 还原公式，"
        "再交给视觉模型校正；当前实现没有引入视觉模型，而是保留原图、RapidOCR 结果和人工校正入口，并补齐了三个工程细节："))
B(("ul", [
    "图像质检：用灰度图的四邻域拉普拉斯方差估计清晰度，结合亮度与分辨率给出 0–1 的质量分；低质量时提示重拍，但绝不丢弃原图。",
    "适配器隔离：OCR 结果统一为 {text, formulas, confidence, engine}，RapidOCR、PaddleOCR、手动输入只是不同 adapter，下游无感知。",
    "不确定性外显：结构化表单默认展开，用户可改题干、换知识点、调难度；置信度低于阈值时用黄色标记，而不是静默采用。",
]))
B(("p", "中期版本接入 RapidOCR：使用 PP-OCR 的 ONNX 模型在 CPU 上完成检测与识别，不依赖 GPU 或外网视觉接口；"
        "输出统一为 {text, confidence, engine}，再进入人工校正与语义理解。PaddleOCR 仍是可选适配器。"))
B(("p", "录入前必须先确定题目所属科目。理解阶段只在所选科目内召回知识点；如果该科目还没有知识图谱，系统不会回退到数学或物理，而是自动以科目名和题干检索网络，抽取候选知识点写回图谱，再把候选返回识别结果，用户不需要手工填写知识点。"))
B(("p", "录入方式除拍照与手动粘贴外，还支持 TXT、Markdown、DOCX、PDF 文件导入；后端按题号或空行拆成多道题，前端逐题校对后批量保存。每道题可标记为错题、普通题或例题，只有错题会触发掌握度下调，普通题与例题只进入复习题库。"))
B(("p", "公式处理采用「识别 + 结构保留」：题干中的 $...$ 片段被抽出为 formulas 字段，同时保留在原文中；"
        "前端用轻量 LaTeX→Unicode 渲染（分式、根号、上下标、希腊字母）保证离线可读，避免依赖 CDN 上的 KaTeX。"))

B(("h2", "3.2 语义理解与错因分类"))
B(("p", "理解层的目标不是「读懂题」，而是产出可入库、可检索、可解释的结构化字段。我们定义了严格 Schema：学科、规范化题干、公式列表、参考答案、"
        "1–3 个知识点（含置信度）、错因类型、错因说明、解题步骤、难度。LLM 通过 JSON 模式输出，服务端再做三类校验：JSON 可解析、"
        "知识点 ID 必须存在于图谱、枚举字段必须合法；任一失败即降级到离线引擎。"))
B(("p", "离线引擎由三部分组成：① 三路检索召回候选知识点（见 3.3）；② 基于线索词的错因分类；③ 结合先修掌握度生成错因说明。"
        "错因分类体系参考 Radatz 的错误分析框架与 Newman 的解题错误层级[22][23]，落为 6 类：概念性、程序性、计算性、审题、策略性、表达性。"
        "例如「符号」「开方」「单位换算」指向计算性，「看错」「漏读」指向审题，「没想到」「辅助线」指向策略性。"))
B(("p", "之所以保留规则引擎，一方面是为了无 Key 演示，另一方面是它提供了可审计的基线：当 LLM 输出与规则冲突时，"
        "系统会同时记录两者，便于后续做一致性分析。中期版本尚未引入模型微调，LLM 主要承担题意规范化与错因措辞，不参与最终排期决策。"))

B(("h2", "3.3 知识图谱与三路混合检索"))
B(("h3", "3.3.1 图谱构建"))
B(("p", "图谱覆盖初中/高中数学、物理与计算机408四门课程，共 119 个知识点、160 条先修边，其中计算机408 为 50 个知识点、132 道题。节点包含学段、章节、别名与简述；"
        "边权表示依赖强度，人工按「缺了它是否必然做不出后继题」估计。除同学科先修外，还加入了 5 条跨学科边（如「平面向量→受力分析」），"
        "用于解释物理题中的数学工具缺陷。当前图谱经拓扑排序检查无环；新增边仍需在后续版本做在线环检测。"))
B(("p", "先修关系并非越多越好。我们把边分为「强依赖」（w≥0.7，缺了基本做不出）与「弱关联」（0.4≤w<0.7，影响效率但不阻断），"
        "溯源与门控主要沿强依赖边传播。这一区分直接影响了 3.4 的补漏链扩展规则。"))

B(("h3", "3.3.2 三路召回与融合"))
B(("p", "单一检索在短题干上都不稳定：纯向量容易召回语义相近但知识点不同的题；纯 BM25 对同义表述不敏感；纯图检索又依赖初始命中。"
        "因此系统并行运行三路，再用倒数排名融合（RRF）合并[16]："))
B(("code", "score(d) = Σ_r  w_r / (k + rank_r(d)),   k = 60\n"
           "r ∈ {vector, bm25, graph},  w = {1.0, 1.2, 0.8}"))
B(("p", "向量路由字符 1–3 gram 的 hashing trick 生成 768 维稀疏向量，做 sublinear TF 与 L2 归一化[17]。它不需要训练与 GPU，"
        "对中文短文本的召回可用；缺点是缺乏真正的语义泛化，因此我们用别名与图谱扩展补偿。关键词路使用 BM25（k1=1.5, b=0.75）[15]，"
        "中文切分为「二元组 + 三元组」，刻意去掉单字，避免「的」「求」等高频字造成噪声。图路以关键词/向量前几名为锚点，"
        "沿先修边向上扩展一层，只贡献「新增邻居」，避免与锚点重复计分。"))
B(("p", "一个容易被忽略的细节是：早期版本把锚点本身也放进图路排名，导致同一个知识点被三路重复加分，出现「二次函数」压过更具体的「顶点式」的现象。"
        "改为只扩展邻居后，Q001 的主知识点从「二次函数图象与性质」纠正为「二次函数顶点式与最值」；当前 170 条查询的 Recall@1 为 74.7%。"))

B(("h2", "3.4 可解释根因溯源"))
B(("h3", "3.4.1 噪声与门打分"))
B(("p", "我们把先修关系视为噪声与门（noisy-AND）约束：后继知识点出错，在先修掌握度不足的前提下，更可能是先修缺陷传导所致。"
        "对每个候选根因 r，定义得分："))
B(("code", "s(r) = (1 - m_r)^0.8 · (Π w_i)^0.8 · λ_type^depth · δ_type · (1 + 0.18·min(e_r, 4))\n"
           "m_r: BKT 掌握概率；Π w_i: 路径依赖强度乘积；λ_type: 错因类型对应的深度衰减；\n"
           "δ_type: 直接知识点的折扣；e_r: 近 30 天该点错误次数"))
B(("p", "λ 与 δ 由错因类型决定：概念性错误更可能来自更深的先修（λ=0.96，δ=0.55），计算性错误更可能就在本题（λ=0.72，δ=0.95），"
        "审题错误则几乎不外推（λ=0.55，δ=1.10）。得分经 softmax（温度 T 在合成数据上校准为 0.09）归一化为置信度。这一形式与 DINA/噪声与门认知诊断模型同源[10]，"
        "也是学生建模贝叶斯网络的简化版[11]；区别在于我们显式加入了错因类型先验与近期错误证据。"))
B(("p", "直接知识点的折扣是必要的：如果学生本次错在「二次函数求最值」，而「因式分解」只有 42%，模型不应简单地说「根因就是本题」。"
        "但折扣不能过大，否则会把「本来就该补本题」误判成「一定要往上追」。中期参数是在合成模拟数据上人工校准的，真实数据校准列入下一阶段。"))

B(("h3", "3.4.2 两阶段补漏链"))
B(("p", "只给一个「主导缺陷」在教学上仍不够：学生需要知道「从哪一级开始补」。因此我们设计了第二阶段——从主导缺陷出发，"
        "沿强依赖边（w≥0.5）继续上溯，只要父节点掌握度仍低于 0.6，就把它纳入链，最多再扩展 3 层。最终输出「补漏起点 → … → 错题关联点」的完整链。"))
B(("p", "以 Q001 为例（图 2）：主导缺陷是「二次函数顶点式与最值」（掌握度 44%），继续上溯依次经过「二次函数」（55%）、「配方法」（36%），"
        "止于「因式分解」（42%）。最终建议不是「再刷一道二次函数题」，而是「先补因式分解，再沿配方法→二次函数→顶点式回归原题」。"
        "这条链与开题 PPT 中给出的教学案例完全一致，也说明模型没有停留在「就题论题」。"))
B(("img", str(ASSETS / "trace_chain.png"), "图 2  Q001 的可解释补漏链（含掌握度与依赖强度）", 16.0))

B(("h3", "3.4.3 证据回写"))
B(("p", "一次真实错误会作为证据回写掌握度：链尾（错题关联点）按 BKT 的「答错」似然更新，链上先修按路径强度折减，"
        "避免一次错误把整条链过度拉低。这样，下一轮溯源与排期都能看到这次错误的影响，闭环才真正成立。"))

B(("h2", "3.5 双通道自适应复习"))
B(("h3", "3.5.1 记忆通道：FSRS-4.5"))
B(("p", "记忆通道采用 FSRS-4.5 的可提取性函数与稳定性更新[6]。给定稳定性 S 与距上次复习的天数 t，保留率为："))
B(("code", "R(t, S) = (1 + 19/81 · t / S)^(-0.5)\n"
           "I(S, r*) = S / (19/81) · (r*^(-2) - 1)      # 目标保留率 r*=0.90 时的间隔\n"
           "S' = S · (1 + e^{w8} · (11-D) · S^{-w9} · (e^{w10(1-R)} - 1) · hard · easy)\n"
           "D' = w7·D0(4) + (1-w7)·(D - w6·(G-3))"))
B(("p", "参数采用 FSRS-4.5 公开默认值（w1…w17），难度 D∈[1,10]，稳定性 S 限制在 0.25–365 天。选择 FSRS 而不是固定 1/2/4/7/15 天表，"
        "是因为它把「难度」与「稳定性」分开建模，能解释为什么同一知识点对不同学生的间隔不同；同时它是开源的，参数可审计。"))
B(("p", "这与艾宾浩斯遗忘曲线并不矛盾：艾宾浩斯给出了「先快后慢」的定性规律[3]，FSRS 则用幂函数给出了可计算的形式；"
        "SM-2 是最早的工程化尝试[4]，后续的半衰期回归[5]与 FSRS 都在同一脉络上。我们在报告中保留艾宾浩斯曲线作为解释工具，"
        "在实现中使用 FSRS 作为排期引擎。"))

B(("h3", "3.5.2 掌握通道与前置门控"))
B(("p", "掌握概率用 BKT 维护[7]：答对/答错分别按 slip=0.10、guess=0.20 做贝叶斯更新，再叠加 learn=0.15 的学习转移。"
        "与记忆通道不同，BKT 回答的是「会不会」，FSRS 回答的是「还记不记得」，两者不能互相替代。"))
B(("p", "每日队列的优先级为："))
B(("code", "priority = 0.45·(1-R) + 0.35·(1-p) + 0.20·min(1, e_14/4)\n"
           "         + 0.12·[已到期] + 0.16·min(1, overdue/30) + 0.06·[存在前置缺口]"))
B(("p", "前置门控是这套排期与普通 SRS 最大的不同：对任一知识点，若其直接先修的掌握度低于 0.60，队列会同时标注「先补 X 再回来」，"
        "并在复习该点时把间隔压到不超过 2 天，促使学生先处理前置。这样做的依据是课程学习中的「先修就绪」思想[27]："
        "在未具备先修技能时反复练习后继任务，收益低且容易形成挫败。"))
B(("p", "需要强调的是，门控不是硬阻断。系统仍允许学生复习任意知识点，只是把「先补前置」作为高优先级建议显式呈现——"
        "这符合真实学习场景，也避免系统过度约束。"))
B(("p", "在展示层，系统把优先级进一步落成具体题目：每个知识点按当前掌握度选择难度最接近的一道题，前置未达标时优先调取前置知识点的题；"
        "按科目各生成 4 个复习任务、共 8 个，分科缓存；用户录入的错题优先，错题不足的知识点按图谱生成题目。学生看到的不再是「今天该复习哪几个知识点」，"
        "而是「数学先做哪 4 个、物理先做哪 4 个」。"))
B(("p", "当某科目错题不足时，计划不会留空：系统按知识图谱节点生成一道简答题；配置 LLM 时由模型命题，无 Key 时用离线模板题。新科目与新知识点在录入时写入图谱，不依赖预置题库。"))
B(("p", "生成题优先检索网络上的同知识点例题与原题；检索到资料时由 LLM 参考原题改写，任务里保留原题链接；检索不到时再由 LLM 或离线模板命题。所有新题都会要求给出参考答案，历史空答案也已批量补全。"))
B(("p", "对大学限选课等新科目，系统以「科目名、题目、知识点」为查询检索 Bing，再用 LLM 从检索结果中抽取 3 到 6 个知识点写入图谱；网络或模型不可用时保留用户录入的知识点，保证保存流程不被阻塞。"))

B(("h2", "3.6 学生可干预与科目冷启动"))
B(("p", "为避免语义理解把新科目录入强行归到数学或物理，系统要求学生在识别前先选定科目，理解阶段只在所选科目内召回候选知识点。"
        "若该科目还没有知识库，系统不会回退到既有学科，而是以「科目名、题干、知识点」检索网络，抽取 5–10 个知识点并写入先修边；"
        "网络或模型不可用时保留用户录入的知识点，保证保存流程不被阻塞。"))
B(("p", "题目类型分为错题、普通题、例题三类。只有错题触发掌握度证据回写；普通题与例题进入题库和复习计划，但不会因为“做错”而下调掌握度。"
        "文件导入支持 TXT、Markdown、DOCX、PDF，并按顶层题号拆分多题，保留大题下的小问层级。"))
B(("p", "学生可以在「设置」中调整每日每科任务数、复习重点和自由提示词；保存后计划缓存清空，下一次生成按新偏好执行。"
        "系统把主应用限定在本机运行，只把 AI 提示词与 AI 计划接口暴露到局域网（8788），题库、重置等接口不对外暴露，并支持可选 API 令牌。"))

B(("pagebreak",))
B(("h1", "四、系统实现"))
B(("h2", "4.1 工程结构"))
B(("code", "cuoti-trace/\n"
           "├── run.py                  一键启动\n"
           "├── cuoti/\n"
           "│   ├── app.py              HTTP API + 静态资源\n"
           "│   ├── bench.py            离线评测（溯源/检索/排期）\n"
           "│   └── core/\n"
           "│       ├── config.py       参数与环境变量\n"
           "│       ├── db.py           SQLite 建表、播种、读写\n"
           "│       ├── seed_kg.py      知识图谱与 170 道种子题\n"
           "│       ├── text.py         归一化、分词、公式抽取\n"
           "│       ├── embed.py        哈希向量（回退）\n"
           "│       ├── semantic.py     BGE 语义向量\n"
           "│       ├── bm25.py         BM25\n"
           "│       ├── retrieve.py     三路检索 + RRF\n"
           "│       ├── kg.py           DAG 路径算法\n"
           "│       ├── trace.py        noisy-AND 溯源 + 补漏链\n"
           "│       ├── scheduler.py    FSRS + BKT + 门控\n"
           "│       ├── llm.py          OpenAI 兼容适配器\n"
           "│       ├── ocr.py          图像质检 + OCR 适配\n"
           "│       ├── understand.py   LLM/离线双引擎\n"
           "│       ├── plan.py         每日题目清单\n" + "│       └── report.py       周诊断报告\n"
           "├── web/                    单页前端（HTML/CSS/JS）\n"
           "├── scripts/                演示图、评测图、自测\n"
           "└── docs/                   最终报告与演示脚本"))

B(("h2", "4.2 API 设计"))
B(("p", "主应用与 AI API 分离：主应用只监听 127.0.0.1:8787；AI API 监听 0.0.0.0:8788，仅提供 /api/ai/health、/api/ai/preferences、/api/ai/plan，用于学生调整提示词与获取计划，可选 X-API-Key 鉴权。"))
B(("table", ["方法", "路径", "说明"], [
    ["GET", "/api/state", "首页聚合：统计、今日队列、最近溯源、遗忘曲线"],
    ["GET", "/api/kg", "图谱节点、边与掌握度"],
    ["GET", "/api/kg/trace?kp=", "指定知识点的溯源、就绪度与邻近错题"],
    ["GET/POST", "/api/questions", "错题列表 / 新增错题（自动溯源并回写掌握度）"],
    ["GET", "/api/questions/{id}", "错题详情、溯源链、复习记录"],
    ["POST", "/api/capture", "图片/演示样例 → 质检 + 识别 + 理解"],
    ["GET", "/api/review/today", "今日复习队列"],
    ["POST", "/api/review/grade", "记录评分，更新 FSRS/BKT"],
    ["GET", "/api/report/weekly", "周诊断报告（?format=md 导出）"],
    ["GET/POST", "/api/bench", "读取 / 运行离线评测"],
    ["POST", "/api/settings/llm", "运行时写入模型配置"],
], [2.4, 6.4, 7.6]))

B(("h2", "4.3 前端与交互"))
B(("p", "前端是单页应用，共 7 个页面：概览、题目录入、错题库、溯源图谱、复习计划、诊断报告、技术评测。"
        "图谱用 SVG 手写力导向布局，支持拖拽、缩放、点击上溯，并用颜色编码掌握度；溯源链用「起点—中间—主导—目标」四类节点区分角色；"
        "复习页按数学、物理、计算机408 分开，各给出 4 个复习任务：每题标注知识点、补漏/巩固类型、预计用时与推荐理由，点开即可做题并按实际感受评分；知识点优先级折叠在下方，避免把内部排序逻辑堆到学生面前。"))
B(("img", str(ASSETS / "ui_dashboard.png"), "图 3  系统概览页（实时数据）", 16.0))
B(("pagebreak",))
B(("img", str(ASSETS / "ui_review.png"), "图 4  数学复习清单：4 个复习任务（错题或图谱生成题）、完成进度与补漏提示；物理另列", 15.5))
B(("p", "前端不引入任何 CDN 资源：字体使用系统中文字体，图表用 SVG 手绘，公式用自实现的 LaTeX→Unicode 渲染。"
        "这样即使答辩现场断网，页面也能完整显示。"))

B(("h2", "4.4 安全与隐私"))
B(("p", "原型默认只监听 127.0.0.1，所有数据保存在本地 SQLite；图片上传限制 8MB，文件名随机化，静态资源只允许白名单目录，"
        "避免路径穿越。大模型 Key 优先存入系统凭据库，`.env` 只保留 base_url/model；主应用支持 Basic Auth、拒绝外部 Origin 的写请求，AI API 支持 token 与 CORS 白名单。"
        "仍没有多用户隔离与数据库加密，这是投入真实校园场景前必须补齐的一环。"))

B(("pagebreak",))
B(("h1", "五、实验与评测"))

B(("h2", "5.1 实验设置"))
B(("p", "当前没有真实学生数据，因此评测分为两部分：一是基于种子数据的检索实验，二是基于生成式学生模拟的溯源与排期实验。"
        "模拟实验的定位是「方法可行性验证」，不是教学效果证明，这一点在结论中会再次强调。"))
B(("ul", [
    f"检索：{R['queries']} 条固定查询（从种子错题中选取），以题干为查询，主知识点为金标准，统计 Recall@1/3/5 与 MRR。",
    f"溯源：{T['samples']} 个合成案例。对每个目标知识点，随机给祖先节点分配缺陷值，取「缺陷 × 路径强度 × 深度衰减」最大者为金标准根因，"
    "再由模型在只知道掌握度与错因类型的条件下推断。随机种子固定为 42，可复现。",
    "排期：24 个知识点 × 90 天 × 3 个随机种子。记忆模型相同，只改变排期策略；复习成功概率由当前保留率决定，"
    "学习增益受先修就绪度调制。",
]))

B(("h2", "5.2 根因溯源"))
B(("table", ["指标", "本文", "直接知识点基线", "最低掌握度基线"], [
    ["Top-1 准确率", pct(T["top1"]), pct(T["baseline_direct_top1"]), pct(T["baseline_min_mastery_top1"])],
    ["Top-3 准确率", pct(T["top3"]), "—", "—"],
    ["MRR", f"{T['mrr']:.4f}", "—", "—"],
    ["上游根因 Top-1（%d 例）" % T["upstream_cases"], pct(T["upstream_top1"]), "0.0%", "—"],
    ["自身根因 Top-1（%d 例）" % T["direct_cases"], pct(T["direct_top1"]), "100%", "—"],
], [7.0, 4.0, 3.4, 3.4]))
B(("p", f"整体 Top-1 为 {pct(T['top1'])}，Top-3 为 {pct(T['top3'])}，MRR 为 {T['mrr']:.3f}。Top-3 接近饱和说明：即使模型没有把根因排在第一，"
        f"正确根因也几乎总在候选前三，学生只需在少量候选中确认。分条件看，当根因就在本题时模型有 {pct(T['direct_top1'])} 的概率保持不误判，"
        f"当根因在上游时模型有 {pct(T['upstream_top1'])} 的概率直接命中——后者是「溯源」真正创造价值的部分，因为不做溯源时该指标为 0。"))
B(("p", f"与两个基线的对比更能说明问题：直接知识点基线在整体上看似不低（{pct(T['baseline_direct_top1'])}），但它把「上游根因」全部判错；"
        f"最低掌握度基线只有 {pct(T['baseline_min_mastery_top1'])}，因为它会被路径更远、但与本题弱相关的低分节点误导。本文模型同时利用路径强度、深度衰减与错因类型，"
        "在上游案例上明显优于两者。"))
B(("p", f"置信度方面，命中样本的平均置信度为 {T['mean_confidence_hit']:.3f}，未命中为 {T['mean_confidence_miss']:.3f}，方向正确但分离度有限；高置信且错误的样本占 {pct(T['overconfident_wrong_rate'], 2)}。"
        "这说明当前的 softmax 置信度只能作为「参考强度」，不能当作严格的概率。产品上我们因此始终展示 Top-3 候选与完整链条，"
        "而不是只报一个答案。"))

B(("h2", "5.3 三路混合检索"))
B(("table", ["指标", "数值"], [
    ["Recall@1", pct(R["recall_at_1"])],
    ["Recall@3", pct(R["recall_at_3"])],
    ["Recall@5", pct(R["recall_at_5"])],
    ["MRR", f"{R['mrr']:.4f}"],
], [8.0, 4.0]))
B(("p", f"{R['queries']} 条查询中，{pct(R['recall_at_1'])} 的首位命中正确主知识点，{pct(R['recall_at_5'])} 的前五名包含正确知识点。失败案例主要集中在两类："
        "一是题干几乎没有学科术语（如只给符号与图形描述），二是跨学段同名概念（如「函数」）。前者需要多模态模型读图，"
        "后者需要章节上下文，已列入下一阶段。"))

B(("h2", "5.4 复习排期模拟"))
B(("table", ["策略", "复习时点保留率", "每知识点复习次数", "最终掌握度", "先修违规率"], [
    ["固定间隔 1/2/4/7/15/30", pct(S["fixed"]["avg_retention_at_review"]), f"{S['fixed']['reviews_per_kp']:.2f}",
     pct(S["fixed"]["final_mastery"]), pct(S["fixed"]["gate_violation_rate"], 2)],
    ["纯 FSRS-4.5", pct(S["fsrs"]["avg_retention_at_review"]), f"{S['fsrs']['reviews_per_kp']:.2f}",
     pct(S["fsrs"]["final_mastery"]), pct(S["fsrs"]["gate_violation_rate"], 2)],
    ["FSRS + 掌握度调制", pct(S["gated"]["avg_retention_at_review"]), f"{S['gated']['reviews_per_kp']:.2f}",
     pct(S["gated"]["final_mastery"]), pct(S["gated"]["gate_violation_rate"], 2)],
    ["双通道 + 前置门控（本文）", pct(S["dual"]["avg_retention_at_review"]), f"{S['dual']['reviews_per_kp']:.2f}",
     pct(S["dual"]["final_mastery"]), pct(S["dual"]["gate_violation_rate"], 2)],
], [6.6, 3.4, 3.2, 2.8, 2.6]))
B(("p", f"固定间隔策略把复习时点保留率做到 {pct(S['fixed']['avg_retention_at_review'])}，代价是每知识点 {S['fixed']['reviews_per_kp']:.1f} 次复习；"
        f"FSRS 类策略只用了约 3.3 次，保留率仍保持在 93% 左右，复习量下降约一半。本文的双通道策略在 FSRS 基础上多投入约 "
        f"{(S['dual']['reviews']-S['fsrs']['reviews'])/S['fsrs']['reviews']*100:.1f}% 的复习，换来最终掌握度 {pct(S['dual']['final_mastery'])}、"
        f"先修违规率最低（{pct(S['dual']['gate_violation_rate'], 2)}，相对纯 FSRS 的 {pct(S['fsrs']['gate_violation_rate'], 2)} 下降约 "
        f"{(S['fsrs']['gate_violation_rate']-S['dual']['gate_violation_rate'])/S['fsrs']['gate_violation_rate']*100:.0f}%）。"))
B(("p", f"需要诚实说明：在「每知识点复习次数」这一效率指标上，本文并不是最高的（{S['dual']['efficiency']:.3f} vs 纯 FSRS 的 {S['fsrs']['efficiency']:.3f}），"
        "因为前置门控会额外安排先修补漏。我们选择接受这部分成本，理由是它把「复习顺序」纳入了优化目标，"
        "而纯 FSRS 只优化记忆。是否值得，需要真实学生数据来验证。"))
B(("img", str(ASSETS / "bench_summary.png"), "图 5  溯源与排期评测结果", 16.0))

B(("h2", "5.5 典型案例"))
B(("p", "种子错题 Q001：「已知二次函数 y=x²-4x+3，求它的顶点坐标及最小值。」系统识别主知识点为「二次函数综合应用」，"
        "错因类型为程序性错误，主缺陷定位到「二次函数顶点式与最值」（掌握度 44%），补漏链起点为「因式分解」（42%），"
        "完整链条为：因式分解 → 配方法 → 二次函数图象与性质 → 二次函数顶点式与最值 → 二次函数综合应用。"
        "给学生的建议是「从 42% 的因式分解开始补，每级达到 60% 再进入下一级」。"))
B(("p", "这个案例说明了系统的两个特点：其一，结论不是「多刷二次函数」，而是「先补更靠前的代数基础」；"
        "其二，链上每个节点都带掌握度与依赖强度，学生和家长可以逐级核对，而不是接受一个黑箱标签。"))

B(("h2", "5.6 局限与威胁"))
B(("p", "学生提示词当前为单用户共享设置，尚不支持按学生 ID 隔离；多学生独立偏好与权限体系列入下一阶段。"))
B(("ul", [
    "数据规模仍有限：119 个知识点、170 道题中计算机408 占 132 道，只能验证流程，不能证明泛化；合成评测的金标准来自我们自己的生成模型，存在循环论证风险。",
    "模拟器简化：排期模拟假设学习增益与先修就绪度线性相关，真实学习更复杂，可能存在动机、疲劳等混杂因素。",
    "无模型环境只能使用字符 n-gram 哈希，同义改写能力有限；语义模型权重需单独下载。",
    "单用户：目前只有一条学习轨迹，多用户冷启动、跨用户先验迁移尚未实现。",
    "OCR 精度未做系统评测：RapidOCR 对印刷体较好，手写与复杂公式仍可能出错，保存前需要人工校正。",
]))

B(("pagebreak",))
B(("h1", "六、完成度与下一步"))

B(("h2", "6.1 对照开题预期"))
B(("table", ["开题预期", "中期状态", "说明"], [
    ["多模态识别 Demo", "完成（RapidOCR + 适配器）", "真实 OCR 精度需在下一阶段系统评估"],
    ["可解释溯源链", "完成", "Q001 复现教学案例；合成模拟评测"],
    ["按遗忘曲线排期", "完成", "FSRS + BKT + 门控；90 天模拟"],
    ["周诊断报告", "完成", "页面生成 + Markdown 导出"],
    ["Beta 演示与自测", "完成", "一键启动；自测脚本覆盖核心 API"],
], [5.4, 6.2, 6.0]))
B(("p", "按开题的 12 周计划，目前处于 M3 中段：M1（环境与 OCR）与 M2（知识点抽取、向量库、图谱）已完成；"
        "M3（溯源与遗忘曲线）已完成核心算法并在模拟数据上验证；M4（前后端联调、Beta 演示）提前完成了大部分。"))

B(("h2", "6.2 下一阶段计划"))
B(("table", ["时间", "任务", "验收标准"], [
    ["第 9–10 周", "接入真实 PaddleOCR 与 LaTeX-OCR，采集 50 道真实错题做端到端测试", "公式还原可用率 ≥ 80%；人工校正时间 ≤ 30 秒/题"],
    ["第 10–11 周", "在真实查询上评测已接入的 BGE 语义检索，校准检索与溯源阈值", f"Recall@5 不低于当前 {pct(R['recall_at_5'])}，并用人工标注校准根因排序"],
    ["第 11 周", "邀请 5–8 名同学试用两周，收集复习日志", "形成真实数据上的校准集与访谈记录"],
    ["第 12 周", "多用户、教师端、演示视频与答辩材料", "Beta 版本可稳定演示 10 分钟"],
], [3.0, 8.4, 5.6]))

B(("h2", "6.3 风险与对策"))
B(("table", ["风险", "影响", "对策"], [
    ["OCR 对 hanwriting/公式混排识别差", "结构化字段错误，污染图谱统计", "原图保留 + 置信度阈值 + 强制人工确认；先用印刷体题目"],
    ["LLM 输出不稳定", "知识点/错因漂移", "JSON Schema + 图谱 ID 校验 + 规则兜底 + 双引擎一致性抽检"],
    ["图谱冷启动不全", "溯源链断裂", "先覆盖高频章节；允许人工补边；对缺失边降级为「未发现更强先修」"],
    ["真实数据不足", "无法证明教学效果", "先做小样本可用性测试；把「效果验证」与「方法验证」分开表述"],
], [5.0, 5.2, 7.0]))

B(("pagebreak",))
B(("h1", "七、结论"))
B(("p", "当前工作完成了一套可运行、可解释、可降级的错题复习原型：它能把一张错题照片转成结构化记录，"
        "沿知识图谱给出「根因 + 补漏链」，把记忆状态与掌握状态合成每日队列，并生成可导出周报。"
        f"在模拟数据上，溯源 Top-3 达到 {pct(T['top3'])}，检索 Recall@5 达到 {pct(R['recall_at_5'])}，"
        f"双通道排期在复习量约为固定间隔一半的前提下把最终掌握度做到 {pct(S['dual']['final_mastery'])}。"))
B(("p", "更重要的是，系统把「不确定性」放在了明面上：识别有置信度、溯源有 Top-3、排期有理由、报告有证据链。"
        "这与我们最初的问题意识一致——错题本缺的不是存储，而是解释与行动。下一阶段的关键，不是继续堆功能，"
        "而是用真实学生的数据校准参数，证明「先补前置」确实比「就题刷题」更有效。"))

B(("pagebreak",))
B(("h1", "参考文献"))
refs = [
    "中华人民共和国教育部. 义务教育数学课程标准（2022 年版）[S]. 北京: 北京师范大学出版社, 2022.",
    "中华人民共和国教育部. 普通高中数学课程标准（2017 年版 2020 年修订）[S]. 北京: 人民教育出版社, 2020.",
    "Ebbinghaus H. Über das Gedächtnis: Untersuchungen zur experimentellen Psychologie[M]. Leipzig: Duncker & Humblot, 1885.",
    "Woźniak P A, Gorzelańczyk E J. Optimization of repetition spacing in the practice of learning[J]. Acta Neurobiologiae Experimentalis, 1994, 54(1): 59-62.",
    "Settles B, Meeder B. A trainable spaced repetition model for language learning[C]//Proceedings of ACL 2016. 2016: 1848-1858.",
    "Ye J. FSRS: A modern, efficient spaced repetition scheduler[EB/OL]. GitHub: open-spaced-repetition/free-spaced-repetition-scheduler, 2024.",
    "Corbett A T, Anderson J R. Knowledge tracing: Modeling the acquisition of procedural knowledge[J]. User Modeling and User-Adapted Interaction, 1995, 4(4): 253-278.",
    "Piech C, Bassen J, Huang J, et al. Deep knowledge tracing[C]//Advances in Neural Information Processing Systems 28. 2015: 505-513.",
    "Nakagawa H, Iwasawa Y, Matsuo Y. Graph-based knowledge tracing: Modeling student proficiency using graph neural network[C]//IEEE/WIC/ACM International Conference on Web Intelligence. 2019: 156-163.",
    "Junker B W, Sijtsma K. Cognitive assessment models with few assumptions, and connections with nonparametric item response theory[J]. Applied Psychological Measurement, 2001, 25(3): 258-272.",
    "Conati C, Gertner A, VanLehn K. Using Bayesian networks to manage uncertainty in student modeling[J]. User Modeling and User-Adapted Interaction, 2002, 12(4): 371-417.",
    "Guo Z, Xia L, Yu Y, et al. LightRAG: Simple and fast retrieval-augmented generation[EB/OL]. arXiv:2410.05779, 2024.",
    "Edge D, Trinh H, Cheng N, et al. From local to global: A graph RAG approach to query-focused summarization[EB/OL]. arXiv:2404.16130, 2024.",
    "Lewis P, Perez E, Piktus A, et al. Retrieval-augmented generation for knowledge-intensive NLP tasks[C]//Advances in Neural Information Processing Systems 33. 2020: 9459-9474.",
    "Robertson S, Zaragoza H. The probabilistic relevance framework: BM25 and beyond[J]. Foundations and Trends in Information Retrieval, 2009, 3(4): 333-389.",
    "Cormack G V, Clarke C L A, Büttcher S. Reciprocal rank fusion outperforms Condorcet and individual rank learning methods[C]//Proceedings of SIGIR 2009. 2009: 758-759.",
    "Weinberger K, Dasgupta A, Langford J, et al. Feature hashing for large scale multitask learning[C]//Proceedings of ICML 2009. 2009: 1113-1120.",
    "Du Y, Li C, Guo R, et al. PP-OCR: A practical ultra lightweight OCR system[EB/OL]. arXiv:2009.09941, 2020.",
    "Li M, Lv T, Chen J, et al. TrOCR: Transformer-based optical character recognition with pre-trained models[C]//Proceedings of AAAI 2023. 2023: 13094-13102.",
    "Blecher L, Cucurull G, Scialom T, et al. Nougat: Neural optical understanding for academic documents[C]//International Conference on Learning Representations (ICLR). 2024.",
    "Blecher L. pix2tex: LaTeX-OCR[EB/OL]. GitHub: lukas-blecher/LaTeX-OCR, 2022.",
    "Radatz H. Error analysis in mathematics education[J]. Journal for Research in Mathematics Education, 1979, 10(3): 163-172.",
    "Newman M A. An analysis of sixth-grade pupils' errors on written mathematical tasks[J]. Victorian Institute for Educational Research Bulletin, 1977, 39: 31-43.",
    "VanLehn K. The behavior of tutoring systems[J]. International Journal of Artificial Intelligence in Education, 2006, 16(3): 227-265.",
    "Cepeda N J, Pashler H, Vul E, et al. Distributed practice in verbal recall tasks: A review and quantitative synthesis[J]. Psychological Bulletin, 2006, 132(3): 354-380.",
    "Karpicke J D, Roediger H L. The critical importance of retrieval for learning[J]. Science, 2008, 319(5865): 966-968.",
    "Bengio Y, Louradour J, Collobert R, et al. Curriculum learning[C]//Proceedings of ICML 2009. 2009: 41-48.",
    "Chen P, Lu Y, Zheng V W, et al. KnowEdu: A system to construct knowledge graph for education[J]. IEEE Access, 2018, 6: 31553-31563.",
    "Lu P, Bansal H, Xia T, et al. MathVista: Evaluating mathematical reasoning of foundation models in visual contexts[C]//International Conference on Learning Representations (ICLR). 2024.",
    "Macina J, Daheim N, Chowdhury S, et al. MathDial: A dialogue tutoring dataset with rich pedagogical properties grounded in math reasoning[C]//Findings of EMNLP 2023. 2023.",
    "Wei J, Wang X, Schuurmans D, et al. Chain-of-thought prompting elicits reasoning in large language models[C]//Advances in Neural Information Processing Systems 35. 2022: 24824-24837.",
    "Sweller J. Cognitive load during problem solving: Effects on learning[J]. Cognitive Science, 1988, 12(2): 257-285.",
]
for i, ref in enumerate(refs, 1):
    B(("ref", f"[{i}] {ref}"))

B(("pagebreak",))
B(("h1", "附录 A  复现实验命令"))
B(("code", "# 环境：Python 3.12，依赖 numpy、Pillow（Word 导出另需 python-docx）\n"
           "pip install numpy pillow python-docx\n\n"
           "# 启动原型\n"
           "python run.py\n"
           "# 打开 http://127.0.0.1:8787\n\n"
           "# 重新生成演示图（图片内嵌 OCR 元数据）\n"
           "python scripts/make_demo_images.py\n\n"
           "# 运行离线评测，结果写入 data/results.json\n"
           "python -m cuoti.bench\n\n"
           "# 端到端自测（临时库，不影响演示数据）\n"
           "python scripts/selftest.py\n\n"
           "# 重新生成最终报告\n"
           "python scripts/build_report.py"))
B(("h1", "附录 B  核心参数"))
B(("table", ["参数", "取值", "说明"], [
    ["EMBED_DIM", "768", "哈希向量维度；BGE 语义向量为 512"],
    ["RRF_K", "60", "RRF 平滑常数"],
    ["BKT_SLIP / GUESS / LEARN", "0.10 / 0.20 / 0.15", "BKT 三参数"],
    ["REVIEW_TARGET", "0.90", "目标记忆保留率"],
    ["FSRS 参数", "w1…w17 默认值", "FSRS-4.5 公开默认"],
    ["PREREQ_GATE", "0.60", "先修达标阈值"],
    ["TRACE_DEPTH_DECAY", "0.85", "未使用类型先验时的默认深度衰减"],
], [5.6, 5.0, 7.0]))
B(("h1", "附录 C  术语表"))
B(("table", ["术语", "含义"], [
    ["DAG", "有向无环图，用于表示知识点先修关系"],
    ["BKT", "贝叶斯知识追踪，估计「是否掌握」的概率"],
    ["FSRS", "Free Spaced Repetition Scheduler，开源间隔重复算法"],
    ["RRF", "Reciprocal Rank Fusion，多路检索排名融合"],
    ["noisy-AND", "噪声与门，认知诊断中表示多个技能需同时具备的约束"],
    ["补漏链", "从最靠前的薄弱先修到错题关联点的完整升级路径"],
], [4.4, 10.0]))


# ---------------------------------------------------------------- Markdown
def render_markdown() -> str:
    out: list[str] = []
    for block in BLOCKS:
        kind = block[0]
        if kind == "cover":
            out.append(f"# {block[1]}\n\n## {block[2]}\n\n**{block[3]}**\n")
        elif kind == "cover_meta":
            out.append("| | |\n|---|---|")
            for k, v in block[1]:
                out.append(f"| {k} | {v} |")
            out.append("")
        elif kind == "pagebreak":
            out.append("\n---\n")
        elif kind == "h1":
            out.append(f"\n## {block[1]}\n")
        elif kind == "h2":
            out.append(f"\n### {block[1]}\n")
        elif kind == "h3":
            out.append(f"\n#### {block[1]}\n")
        elif kind == "p":
            out.append(block[1] + "\n")
        elif kind == "ul":
            for item in block[1]:
                out.append(f"- {item}")
            out.append("")
        elif kind == "table":
            headers, rows = block[1], block[2]
            out.append("| " + " | ".join(headers) + " |")
            out.append("| " + " | ".join(["---"] * len(headers)) + " |")
            for row in rows:
                out.append("| " + " | ".join(str(c) for c in row) + " |")
            out.append("")
        elif kind == "img":
            path, caption, width = block[1], block[2], block[3]
            rel = "assets/" + Path(path).name
            out.append(f"![{caption}]({rel})\n")
            out.append(f"<p align=\"center\"><em>{caption}</em></p>\n")
        elif kind == "code":
            out.append("```text\n" + block[1] + "\n```\n")
        elif kind == "ref":
            out.append(block[1] + "  ")
    return "\n".join(out)


# ---------------------------------------------------------------- DOCX
def set_cell_shading(cell, hex_color: str):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    tcPr.append(shd)


def set_run_font(run, name: str = "宋体", size: float = 10.5, bold: bool = False,
                 color: str | None = None, mono: bool = False):
    run.font.name = "Consolas" if mono else "Times New Roman"
    run.font.size = Pt(size)
    run.bold = bold
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.append(rFonts)
    rFonts.set(qn("w:eastAsia"), "Consolas" if mono else name)


def add_page_number(paragraph):
    run = paragraph.add_run()
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    run._r.append(fld_begin)
    run._r.append(instr)
    run._r.append(fld_end)
    run.font.size = Pt(9)


def shade_paragraph(paragraph, hex_color: str):
    pPr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    pPr.append(shd)


def add_paragraph(doc: Document, text: str, style: str = "body"):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(0)
    pf.space_after = Pt(6)
    pf.line_spacing = 1.5
    run = p.add_run(text)
    if style == "body":
        pf.first_line_indent = Cm(0.74)
        set_run_font(run, "宋体", 10.5)
    elif style == "quote":
        pf.left_indent = Cm(0.6)
        set_run_font(run, "楷体", 10, color="595959")
    return p


def render_docx(dest: Path):
    doc = Document()
    # 页面
    section = doc.sections[0]
    section.page_height = Cm(29.7)
    section.page_width = Cm(21.0)
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.2)
    section.left_margin = Cm(2.4)
    section.right_margin = Cm(2.4)

    # 默认样式
    normal = doc.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")

    # 页脚页码
    footer_p = section.footer.paragraphs[0]
    footer_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    add_page_number(footer_p)

    cover_done = False
    for block in BLOCKS:
        kind = block[0]
        if kind == "cover":
            # 封面留白
            for _ in range(4):
                doc.add_paragraph()
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(block[1])
            set_run_font(run, "黑体", 30, bold=True, color="1F3864")
            p2 = doc.add_paragraph()
            p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run2 = p2.add_run(block[2])
            set_run_font(run2, "宋体", 13, color="404040")
            # 横线
            p3 = doc.add_paragraph()
            p3.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run3 = p3.add_run("—" * 18)
            set_run_font(run3, "宋体", 10, color="BFBFBF")
            p4 = doc.add_paragraph()
            p4.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run4 = p4.add_run(block[3])
            set_run_font(run4, "黑体", 18, bold=True, color="2E75B6")
            for _ in range(6):
                doc.add_paragraph()
        elif kind == "cover_meta":
            table = doc.add_table(rows=0, cols=2)
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            table.autofit = False
            for k, v in block[1]:
                row = table.add_row().cells
                row[0].width = Cm(4.0)
                row[1].width = Cm(8.0)
                p0 = row[0].paragraphs[0]
                p0.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                r0 = p0.add_run(k + "：")
                set_run_font(r0, "宋体", 11, color="595959")
                p1 = row[1].paragraphs[0]
                r1 = p1.add_run(v)
                set_run_font(r1, "宋体", 11, bold=True)

        elif kind == "pagebreak":
            doc.add_page_break()
        elif kind == "h1":
            p = doc.add_paragraph()
            pf = p.paragraph_format
            pf.space_before = Pt(14)
            pf.space_after = Pt(8)
            pf.keep_with_next = True
            run = p.add_run(block[1])
            set_run_font(run, "黑体", 15, bold=True, color="1F3864")
            # 下划线
            pPr = p._p.get_or_add_pPr()
            pBdr = OxmlElement("w:pBdr")
            bottom = OxmlElement("w:bottom")
            bottom.set(qn("w:val"), "single")
            bottom.set(qn("w:sz"), "6")
            bottom.set(qn("w:space"), "2")
            bottom.set(qn("w:color"), "2E75B6")
            pBdr.append(bottom)
            pPr.append(pBdr)
        elif kind == "h2":
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(10)
            p.paragraph_format.space_after = Pt(4)
            p.paragraph_format.keep_with_next = True
            run = p.add_run(block[1])
            set_run_font(run, "黑体", 12.5, bold=True, color="2E75B6")
        elif kind == "h3":
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(3)
            run = p.add_run(block[1])
            set_run_font(run, "黑体", 11.5, bold=True, color="404040")
        elif kind == "p":
            add_paragraph(doc, block[1])
        elif kind == "ul":
            for item in block[1]:
                p = doc.add_paragraph(style="List Bullet")
                p.paragraph_format.space_after = Pt(2)
                p.paragraph_format.line_spacing = 1.4
                run = p.add_run(item)
                set_run_font(run, "宋体", 10.5)
        elif kind == "table":
            headers, rows = block[1], block[2]
            widths = block[3] if len(block) > 3 else None
            table = doc.add_table(rows=1, cols=len(headers))
            table.style = "Table Grid"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            table.autofit = True
            hdr = table.rows[0].cells
            for i, h in enumerate(headers):
                set_cell_shading(hdr[i], "1F3864")
                p0 = hdr[i].paragraphs[0]
                p0.alignment = WD_ALIGN_PARAGRAPH.CENTER
                r0 = p0.add_run(h)
                set_run_font(r0, "黑体", 9, bold=True, color="FFFFFF")
            for ri, row in enumerate(rows):
                cells = table.add_row().cells
                for ci, val in enumerate(row):
                    if ri % 2 == 1:
                        set_cell_shading(cells[ci], "F2F5FA")
                    p0 = cells[ci].paragraphs[0]
                    p0.paragraph_format.space_after = Pt(0)
                    r0 = p0.add_run(str(val))
                    set_run_font(r0, "宋体", 9)
            # 列宽：按内容比例缩放到版心宽度
            if widths:
                scale = 16.0 / max(sum(widths), 0.1)
                ws = [w * scale for w in widths]
                table.autofit = False
                for ci, w in enumerate(ws):
                    table.columns[ci].width = Cm(w)
                for row in table.rows:
                    for ci, cell in enumerate(row.cells):
                        cell.width = Cm(ws[ci])
            # 表头跨页重复
            trPr = table.rows[0]._tr.get_or_add_trPr()
            tblHeader = OxmlElement("w:tblHeader")
            tblHeader.set(qn("w:val"), "true")
            trPr.append(tblHeader)
            for row in table.rows:
                trPr = row._tr.get_or_add_trPr()
                cantSplit = OxmlElement("w:cantSplit")
                trPr.append(cantSplit)
            doc.add_paragraph().paragraph_format.space_after = Pt(2)
        elif kind == "img":
            img_path, caption, width = block[1], block[2], block[3]
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(2)
            p.add_run().add_picture(img_path, width=Cm(width))
            cap = doc.add_paragraph()
            cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
            cap.paragraph_format.space_after = Pt(8)
            rc = cap.add_run(caption)
            set_run_font(rc, "宋体", 9, color="595959")
        elif kind == "code":
            p = doc.add_paragraph()
            pf = p.paragraph_format
            pf.left_indent = Cm(0.4)
            pf.space_before = Pt(4)
            pf.space_after = Pt(6)
            pf.line_spacing = 1.15
            shade_paragraph(p, "F5F7FA")
            run = p.add_run(block[1])
            set_run_font(run, "宋体", 8.5, mono=True)
        elif kind == "ref":
            p = doc.add_paragraph()
            pf = p.paragraph_format
            pf.left_indent = Cm(0.74)
            pf.first_line_indent = Cm(-0.74)
            pf.space_after = Pt(3)
            pf.line_spacing = 1.3
            run = p.add_run(block[1])
            set_run_font(run, "宋体", 9)

    doc.save(str(dest))
    print("saved", dest)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    md = render_markdown()
    (DOCS / "最终报告.md").write_text(md, encoding="utf-8")
    print("saved", DOCS / "最终报告.md", len(md), "chars")
    render_docx(DOCS / "最终报告.docx")


















