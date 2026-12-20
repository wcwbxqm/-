# 错题溯源与自适应复习

大学基础课练习项目。选科后录入题目，校对知识点与答案，查看先修路径，再按当天清单复习。内置 170 道样题、119 个知识点和 152 条同科先修边；原计算机 408 已拆成数据结构、计算机组成原理、操作系统、计算机网络四门独立学科。数学、物理与四门计算机课程只覆盖部分内容。数据库仍保留 8 条跨学科候选先修边（包括 3 条组成原理→操作系统），但单科图谱只加载同科边，避免跨科排期污染；若需要跨科先修，应在后续版本增加明确的跨科模式。

## 错因验证

选择“错因验证”，或在题库打开 Q139。先输入 `4000`，系统会把删除第 1 个元素改为删除第 2 个元素。第二次仍填 `4000` 和改填 `3996`，会得到两种不同的解释。系统列出每种解法的计算结果和反例，再给一道新情境练习。答对后，24 小时后的复测会出现在首页和复习计划中。

支持 6 门课、8 类内置数值题，可以自己修改题目参数。系统用 33 种预设错误算法和 8 种标准算法选择对照题，模型接口未配置时也能使用。旧版数据库启动时自动建表。详见[演示、支持题型及选题实验](docs/错因验证.md)。

另有“用模型扩展题型”入口：输入学科、题型名称和可选示例，模型提出变量、标准算式、错误解法和题干模板；本地程序校验表达式、参数和模板后显示草案，用户确认后才加入题型列表。动态题型默认按精确有理数判分，根号、三角函数、对数等实数表达式可要求按近似值判分；未绑定知识点的题型不会更新掌握度，确认后的题型按档案保存。没有内置题型可用的题目，可以在题目详情页点击“用模型匹配动态题型”，模型从已确认的动态题型中匹配并抽取参数，匹配结果仍需核对。页面的“管理扩展”可以把动态题型停用、重新启用或编辑定义；停用后不再出现在题型列表和模型匹配候选中，已有验证记录仍可查看。编辑会重新校验并记录版本，旧版本保存在版本表中；管理面板的“历史”可以查看版本并恢复旧定义，恢复本身也会生成一个新版本。

证明题、概念解释题和开放答案使用独立的“文本评分”模式：模型生成原题、对照题、迁移题、参考答案、评分要点和常见误解；学生提交文字答案后由模型评分。该模式不计算数值信息增益，不更新知识点掌握度，评分结果需要人工核对。文本题型同样支持停用和重新启用。详见[文本评分](docs/文本评分.md)。

## 在 VS Code 启动

打开含 `run.py` 的目录。Windows 终端选择已初始化 Conda 的 PowerShell 或 Anaconda Prompt。建议使用 64 位 Python 3.12。

```powershell
conda create -n cuoti python=3.12 -y
conda activate cuoti
python -m pip install -r requirements.txt -r requirements-formula.txt
python scripts/prepare_models.py
python run.py
```

打开 <http://127.0.0.1:8787>，输入终端显示的本次登录码。服务重启后随机码会更新，原题库保留。已有环境时跳过第一行。若 VS Code 找不到 `conda`，在 Anaconda Prompt 里运行 `conda init powershell` 后重启 VS Code。

装好依赖后也可以双击 `启动.bat`。它识别项目 `.venv`、常见的 `cuoti` 环境和终端当前的 Python。其他安装位置可以用环境变量 `CUOTI_PYTHON` 指定解释器路径。

- 普通图片由 CPU 版 RapidOCR 读取。单条公式先裁剪，再勾选“单条公式图片转 LaTeX”。`prepare_models.py` 下载约 171 MiB 的专用 ONNX 权重并逐文件核对 SHA-256。已有四个原始权重文件时可用 `python scripts/prepare_models.py --source 文件夹`。
- 只用文字识别可直接安装 `python -m pip install -r requirements.txt`，运行 `python run.py`。公式模型缺失时页面会提示核对。
- 支持 TXT、MD、DOCX 段落及带文字层的 PDF。扫描件需将题目区域另存为图片；每批最多拆 30 题。新科目没有匹配知识点时，识别结果会列出模型或本地规则给出的候选。勾选后保存题目，才会把选中的新知识点加入图谱。候选有效期为 24 小时，也可填写自定义名称。图谱页的“归纳先修关系”会提供待核对的候选。
- 录入后可自动关联或补充多个考点，也可手动调整；错题会更新掌握状态，重复录入同一科同一题不会重复扣减。无法可靠求解的题目以“待补答案”保存，可在题库详情中修订。缺答案的原题不会进入评分清单。
- 设置中的任务数、复习重点、先修达标线和目标保留率会重排剩余任务。出题提示词只用于模型出题。常规复习由学生自评，2 至 4 计作通过。错因验证的练习与复测单独按数值判分。历史周报保存每周最近一次查看时的快照。

## 复习路径演示

1. 在题库搜索 `Q139`，打开顺序表删除题。题号大小写均可，搜索会保留当前科目筛选。
2. 展开“掌握度试算”，选择“复杂度分析”。在新档案和默认设置下，调到 55% 时建议先复习复杂度分析，再练顺序表与数组。调到 85% 时可直接练顺序表与数组。
3. 选择“恢复当前值”，或直接关闭详情。试算只改变这次计算中的一项输入，保留近期复习记录的影响，不写入掌握度、溯源记录或学习计划。已有档案的结果可能不同。
4. 点“在图谱中查看”可定位到本题主考点。图谱显示实际档案下的复习路径。

录题时选择“普通题”或“例题”可保存练习材料，录入本身不会降低掌握度。个人累计错因和错题排行只统计自己录入的错题。图谱和复习计划仍可使用内置知识点与样题。

## 模型与数据边界

程序只读进程环境变量。`.env.example` 是变量说明，应用不读写 `.env`。如果以前将包含密钥的目录发给过他人，应在服务商处撤销原密钥并创建新密钥。

主应用固定监听 `127.0.0.1:8787`。除静态页面、登录和健康检查外，题库、图片、报告与偏好都需认证。网页会话有效期 8 小时。脚本可用本机专用的 `X-API-Key`。服务不提供 HTTP 重置数据或写入模型密钥的接口。

- 默认档案为 `owner`，数据库在 `data/app.db`。多档案时 `CUOTI_USERS` 使用 JSON 对象，键为账户名，值为唯一的 16 至 256 位可见 ASCII 登录码。其他档案各自使用 `data/profiles/账户名/`。本机固定登录码用 `CUOTI_LOCAL_TOKEN`。旧的 `MAIN_AUTH_USER` 与 `MAIN_AUTH_PASSWORD` 仍支持脚本 Basic 认证，请勿混用本机登录配置。
- 只有配置独立 `AI_API_TOKEN` 或 `CUOTI_AI_TOKENS` 时才开启 `0.0.0.0:8788`。令牌与本机登录码必须不同。只在受信局域网使用，HTTP 不加密。`AI_ALLOWED_ORIGINS` 可填写逗号分隔的完整浏览器来源，默认禁用跨域。调用需带 `X-API-Key` 或 `Authorization: Bearer …`。
- 8788 仅提供 `GET /api/ai/health`、`GET /api/ai/plan?subject=数学` 和 `GET/POST /api/ai/preferences`。计划含当前档案的练习题干、参考答案与进度，请勿公开令牌。该端口不能读取整库、上传文件或触发模型付费请求。
- 配置 `LLM_API_KEY` 才启用 HTTPS 模型接口，另有 `LLM_BASE_URL`、`LLM_MODEL`、`LLM_TIMEOUT`。文本解析会发送题干和同科候选，知识点归纳会发送该科近期录入的部分题干。图片仅本地处理。请先去除个人信息。
- `CUOTI_WEB_SEARCH=1` 才查询公开参考链接，查询内容仅包含考点名或对照术语。返回链接供人阅读，网页内容不进入模型提示词。`WEB_ALLOWED_DOMAINS` 可进一步收窄域名范围。
- 个人学习数据仅保存在所选数据目录。复制数据库前先停止应用。交付源码使用 `python scripts/package_release.py`，生成的 ZIP 位于 `dist/`。该脚本按文件清单打包，排除学习记录、密钥文件、上传图片和额外模型。

## 可选 BGE 检索

默认随源码提供量化中文 fastText 静态词向量。已有 BGE 模型时优先使用本机 `data/models/bge-small-zh-v1.5`。安装可选后端后重启应用。

```powershell
python -m pip install -r requirements.txt -r requirements-formula.txt -r requirements-semantic.txt
python scripts/download_semantic_model.py
python run.py
```

可用 `SEMANTIC_MODEL_DIR` 切换本地模型目录。`EMBED_BACKEND` 可取 `auto`、`fasttext`、`bge`、`hash`。实际后端见开发自查页。BGE 权重与 PyTorch 不随源码分发。

## 验证

```powershell
python scripts/selftest.py
python -m unittest discover -s tests -v
python scripts/evaluate.py
python scripts/package_release.py
```

前两项使用临时数据库。公式专项测试在没有权重时会跳过。第三项从 GitHub 获取固定版本的 CMMLU 题干并核对文件摘要。已有文件可用 `--cmmlu 路径` 指向其 `data/test` 目录。最后一项只打包可运行源码、自测和当前技术说明。

## 大规模合成数据与温度校准

`data/synthetic/` 是程序生成的合成数据集（约 20,000 条溯源案例、1,000 名合成学生、约 113,000 条复习事件、1,360 条查询），已被 `.gitignore` 排除，不进入发布包，也不是个人档案。

```powershell
python scripts/generate_synthetic_dataset.py
python scripts/evaluate_synthetic_dataset.py
python scripts/calibrate_trace_temperature.py
python scripts/test_extensions.py
```

这些脚本和 `docs/合成数据说明.md` 会进入源码发布包；大体积合成数据不会。温度校准只对合成分布有效，`trace.py` 的 `confidence_note` 仍明确标注未经真实数据校准。系统凭据库只作为旧版本 API Key 的兼容回退，应用仍不读取 `.env` 文件。

[逐项说明与验证范围](docs/局限与整改.md) · [公开题库检查结果](docs/公开题库自查.json)

仓库此前的答辩材料、截图和 `data/results.json` 留作当时版本的记录。当前实现、启动方法与自查结果以本页和上述两份文件为准。`scripts/simulate_long_use.py` 只重建 `data/simulation` 中的合成日志。请勿把该目录当作个人档案。
