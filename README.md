# 错题溯源 · 自适应复习原型

> 基于本地 OCR、知识点检索与先修图排期的错题复习原型 —— 最终版

把「拍照 → 识别 → 理解 → 溯源 → 排期」串成一条闭环：不只记录错题，而是解释错因、定位薄弱先修，并按遗忘规律安排复习。

- 知识图谱：119 个知识点 / 160 条先修边；覆盖初中、高中、大学；数学、物理、计算机408 分科展示
- 三路混合检索：BGE 语义向量与字符 n-gram 哈希双路（无 BGE 模型时仅哈希）、BM25、图扩展，RRF 融合
- 可解释溯源：noisy-AND 主导缺陷、两阶段补漏链、BKT 证据回写
- 自适应排期：FSRS-4.5 记忆通道、BKT 掌握通道、前置门控
- 每日计划：数学、物理、计算机408 各 4 个复习任务、共 12 个/天；用户错题优先，错题不足时按知识图谱生成题目；生成题先检索网络原题参考
- 科目扩展：录入前先选科目；新科目不会回退到数学或物理；没有匹配知识点时自动联网检索，保存后 AI 根据已有题目归纳知识点与先修边
- 录入方式：拍照、手动粘贴、文件导入（TXT/MD/DOCX/PDF，可自动拆成多题）
- 题目类型：错题、普通题、例题；普通题与例题不扣掌握度
- 参考答案：录入或生成时缺失会自动补全
- 双引擎理解：DeepSeek / OpenAI 兼容接口，无 Key 自动降级离线规则引擎
- 零构建前端：原生 HTML/CSS/JS、SVG，断网也能完整演示

## 快速开始

环境：Python 3.12+，依赖 `numpy`、`Pillow`（系统内置即可）。

```powershell
cd cuoti-trace
python run.py
```

Windows 下也可以直接双击 `启动.bat`。

浏览器打开 <http://127.0.0.1:8787>。

### 学生自定义复习偏好

侧栏「设置」可调整：每日每科任务数、复习重点、复习偏好提示词。保存后计划缓存会清空，下一次生成按新偏好执行。

### 只暴露 AI API

主应用只监听本机：

```text
127.0.0.1:8787
```

只把 AI 提示词与 AI 计划 API 暴露到局域网：

```text
0.0.0.0:8788
```

学生可调用（当前 `.env` 已设置 `AI_API_TOKEN`，请求带 `X-API-Key`）：

```text
GET  /api/ai/health
GET  /api/ai/preferences
POST /api/ai/preferences
GET  /api/ai/plan?subject=数学
```

示例：

```bash
curl -X POST http://<教师机IP>:8788/api/ai/preferences \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <AI_API_TOKEN>" \
  -d '{"plan_per_subject":3,"focus":"基础巩固","study_prompt":"优先概念理解，少做计算量大的题。"}'
```

主应用的题目、文档、重置等 API 在 8788 上返回 404，不会暴露。主应用默认只监听本机，拒绝外部网页 Origin 的写请求；当前 `.env` 已启用 Basic Auth（登录凭据在 `.env` 的 `MAIN_AUTH_*`，不要分享该文件），也可以关闭 `MAIN_AUTH_*` 恢复本机无登录模式。AI API 默认不开放跨域，浏览器调用时需配置 `AI_ALLOWED_ORIGINS`；当前 `.env` 已设置 `AI_API_TOKEN`，学生请求需带 `X-API-Key`，启动时 token 不会打印。

Windows 防火墙只需放行 8788：

```powershell
New-NetFirewallRule -DisplayName "CuotiAI 8788" -Direction Inbound -Protocol TCP -LocalPort 8788 -Action Allow -Profile Private
```

当前原型没有账号体系，`AI_API_TOKEN` 是单一共享令牌，不是多学生登录。若需要每个学生独立提示词与计划，下一步应加学生 ID 与鉴权表。

首次启动会在 `data/app.db` 自动建库并写入种子数据（119 个知识点、160 条先修边、170 道题；其中计算机408 132 道）。

### 3 分钟演示路径

1. **题目录入**：先选科目，粘贴一道题干或上传图片/文件 → 开始识别 → 查看质检/OCR/公式/语义理解 → 保存并生成溯源。
2. **溯源图谱**：点击「二次函数顶点式与最值」，查看「因式分解 → 配方法 → 二次函数 → 顶点式」补漏链。
3. **复习计划**：切换数学/物理/计算机408页签，各完成 4 个复习任务（有错题时用错题，否则由知识图谱生成题目）；对「配方法」打分「良好」，观察掌握度与下次间隔变化。
4. **诊断报告**：查看周诊断、错因分布、行动清单，导出 Markdown。
5. **技术评测**：进入侧栏「技术评测」，查看溯源 Top-1/Top-3 与基线、检索 Recall、90 天排期对比和 25 项自测。

详细台词见 [`docs/演示脚本.md`](docs/演示脚本.md)。

## 技术评测与开发者模式

侧栏「技术评测」默认可见，可直接运行离线评测并查看基线对比。开发者模式（URL 加 `?dev=1`）仍保留给模型设置和调试：

```
http://127.0.0.1:8787/?dev=1#/bench
```

## 配置大模型（可选）

把 `LLM_BASE_URL`、`LLM_MODEL` 写入 `.env`；API Key 优先通过左下角「模型设置」保存到系统凭据库（Windows Credential Manager / macOS Keychain / Linux Secret Service），不会写回 `.env`。如果运行环境没有系统凭据库，可临时用环境变量 `LLM_API_KEY` 提供。**不配置也能完整体验**，此时理解层使用离线规则引擎。

## 目录结构

```
cuoti-trace/
├── run.py                  一键启动
├── cuoti/
│   ├── app.py              HTTP API + 静态资源
│   ├── bench.py            离线评测（溯源/检索/排期）
│   └── core/               文本、向量、BM25、图谱、溯源、排期、报告
├── web/                    单页前端（index.html / styles.css / app.js）
├── data/
│   ├── app.db              SQLite（自动生成）
│   ├── demo_images/        演示错题图（内嵌 OCR 元数据）
│   └── results.json        最近一次评测结果
├── scripts/
│   ├── make_demo_images.py 生成演示图
│   ├── make_figures.py     生成报告插图
│   ├── build_report.py     生成最终报告 md/docx
│   └── selftest.py         端到端自测
└── docs/
    ├── 最终报告.docx / .md / .pdf
    ├── 演示脚本.md
    └── assets/             架构图、溯源链图、评测图、界面截图
```

## 评测

```powershell
python -m cuoti.bench
```

输出 `data/results.json`，并在页面「技术评测」中可视化。当前结果（固定随机种子）：

| 指标 | 数值 |
| --- | --- |
| 溯源 Top-1 / Top-3 | 62.7% / 94.2% |
| 溯源 MRR | 0.782 |
| 溯源基线 Top-1（直接知识点 / 最低掌握度） | 31.6% / 45.6% |
| 知识点检索 Recall@1 / @3 / @5 | 74.7% / 93.5% / 97.1% |
| 检索 MRR | 0.842 |
| 90 天排期复习量（双通道） | 3.51 次/知识点 |
| 最终掌握度（双通道） | 98.5% |
| 先修违规率（双通道 / 纯 FSRS） | 2.07% / 2.17% |

> 说明：上述结果来自**合成学生模拟**与 170 条固定查询，只作开发期自查，不进入答辩，不等同于真实教学效果。

## 自测

```powershell
python scripts/selftest.py
```

自测在临时数据库上启动一个独立端口，覆盖状态、图谱、溯源、采集、入库、复习评分、报告、评测等核心 API，不会污染演示数据。另可运行 `python scripts/test_extensions.py` 检查语义模型、温度校准、合成数据规模和发布包内容。

## 数据重置

停止服务后删除 `data/app.db`，重新启动即可重新播种；或调用 `POST /api/reset`（运行时重置）。

## 技术说明与边界

- **OCR**：默认使用 RapidOCR（PP-OCR 的 ONNX 版本，CPU 可跑），同时保留 PaddleOCR / LaTeX-OCR 适配器。首次使用前执行 `pip install -r requirements-ocr.txt`；文件导入需 `pip install -r requirements-import.txt`；真实手写与公式精度仍需评测。
- **嵌入**：`EMBED_BACKEND=auto`（默认）时，本地 `data/models/bge-small-zh-v1.5` 存在就使用 BGE 语义向量；没有模型或加载失败时回退字符 n-gram 哈希。模型不随仓库提交，下载与缓存见 `scripts/download_semantic_model.py`。
- **大模型**：API Key 优先存系统凭据库，环境变量可覆盖；未配置时走离线规则引擎，两种引擎输出同一 Schema。
- **单用户**：数据库预留 `user_id`，多用户与教师端列入下一阶段。
- **语义模型**：`pip install -r requirements-semantic.txt`，再运行 `python scripts/download_semantic_model.py`；未安装/未下载时自动回退哈希检索。
- **交付打包**：`python scripts/package_release.py` 会生成 `dist/` 压缩包，自动排除 `.env`、数据库、上传文件、模型、语义缓存与 `data/synthetic`；`data/trace_calibration.json`（若存在）会保留，使发布包使用同一温度。

## 答辩交付物

- 可运行原型（本仓库）
- 5 分钟结题报告 PPT：`docs/错题溯源-5分钟结题报告.pptx`（8 页；痛点、架构、技术、Demo、挑战、总结）
- 5 分钟发言稿：`docs/5分钟结题报告发言稿.md` / `.docx`
- 最终答辩 PPT：`docs/错题溯源-最终答辩.pptx`（14 页；功能、核心机制、文献、工具与边界）
- 验收演示 PPT：`docs/错题溯源-验收演示.pptx`（与最终答辩版同步）
- 验收发言稿：`docs/验收发言稿.md` / `docs/验收发言稿.docx`
- 最终报告：`docs/最终报告.docx` / `docs/最终报告.pdf`
- 演示脚本：`docs/演示脚本.md`
- 复习流程截图：`docs/review_walkthrough/index.html` 与 `docs/review_walkthrough/review_flow.gif`
- 30 天使用状态截图：`docs/long_use_walkthrough/index.html` 与 `docs/long_use_walkthrough/long_use_flow.gif`
- 长期模拟脚本：`python scripts/simulate_long_use.py`（会重置演示数据库 data/app.db）
- 答辩口径：`docs/答辩口径.md`（技术分层、追问与避坑）
- 局限与整改记录：`docs/局限与整改.md`（逐项标注已改/部分/未解决）
- 离线评测：`data/results.json` + 页面「技术评测」
- 大规模合成数据说明：`docs/合成数据说明.md`（20,000 条溯源案例、1,000 名合成学生、112,733 条复习事件；不进入 UI 题库，不宣称真实效果）
- 旧版中期汇报 PPT 已归档到 `docs/archive/`

## 参考文献（节选）

完整 32 条见最终报告。核心依据包括：Ebbinghaus (1885)、Woźniak & Gorzelańczyk (1994)、Settles & Meeder (2016)、FSRS-4.5、Corbett & Anderson (1995)、Junker & Sijtsma (2001)、Conati et al. (2002)、LightRAG (2024)、GraphRAG (2024)、BM25 (2009)、RRF (2009)、PaddleOCR (2020)、TrOCR (2023)、Nougat (2024)、Radatz (1979)、Newman (1977)。

## 许可

仅用于课程学习与研究演示。






















