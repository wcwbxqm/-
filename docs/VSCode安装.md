# 在 VS Code 运行源码

## Conda 环境

已安装 Anaconda 或 Miniconda 时，在 VS Code 打开包含 `app.py` 和 `requirements.txt` 的目录，在终端执行以下命令即可。下方的 venv 安装步骤可以跳过。

```powershell
conda create -n cuoti-trace python=3.12 pip -y
conda activate cuoti-trace
python -m pip install -r requirements.txt
python -m pip check
python app.py
```

浏览器访问 [http://127.0.0.1:8787](http://127.0.0.1:8787)。按 Ctrl+C 停止。下次启动只需激活 `cuoti-trace` 并执行 `python app.py`。VS Code 的“Python: Select Interpreter”选择 `cuoti-trace`。双击启动.bat 使用单独的 .venv 环境。

若 PowerShell 无法激活环境，在 Anaconda Prompt 执行 `conda init powershell`，关闭并重新打开 VS Code 终端。也可在能调用 conda 的终端用 `conda run -n cuoti-trace python -m pip install -r requirements.txt` 和 `conda run --no-capture-output -n cuoti-trace python app.py`。

在已激活的环境中执行 `python tests/defense_case.py` 可复算答辩案例。执行 `python -m unittest discover -s tests -v` 可运行全部开发自测。

## Windows 10 / 11 · PowerShell 与 venv

将源码 ZIP 完整解压。用 VS Code 的「文件 → 打开文件夹」打开包含 `app.py` 和 `requirements.txt` 的那一层。选择「终端 → 新建终端」，使用 PowerShell。

### 1. 检查目录和 Python

```powershell
Get-Item .\app.py, .\requirements.txt
py -3.12 --version
```

如果能看到两个文件和 `Python 3.12.x`，直接执行第 2 步。

没有 Python 3.12 时，用下面的命令安装。完成后关闭所有 VS Code 窗口，重新打开项目和终端。

```powershell
winget install -e --id Python.Python.3.12
```

如果电脑没有 winget，可用 [Python 3.12.10 官方 Windows 64 位安装程序](https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe)。安装时保留 pip、Python Launcher，勾选 Add python.exe to PATH。如果 `python --version` 已显示 3.12.x 但没有 py，建环境时用 `python -m venv .venv`。

### 2. 安装项目依赖

逐行执行，上一条完成且没有报错再执行下一条。首次安装需要联网下载 OCR、图像和文档处理依赖。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

最后一条应显示 `No broken requirements found.`。这些命令直接调用项目解释器，无需执行 Activate.ps1，也无需修改执行策略。

如果 VS Code 里仍有导入报错，安装 Microsoft 发布的 Python 扩展，按 Ctrl+Shift+P，运行 `Python: Select Interpreter`，选项目的 `.venv\Scripts\python.exe`。

### 3. 启动

```powershell
.\.venv\Scripts\python.exe .\app.py
```

浏览器打开 [http://127.0.0.1:8787](http://127.0.0.1:8787)。8788 是局域网接口，没有网页。运行时保持终端开启，按 Ctrl+C 停止。以后直接用第 3 步，或双击启动.bat。

### 4. 验证图片识别

选择数学 → 录入题目 → 选择 `samples\求导错题.png` → 读取文件 → 拆题并核对。应出现两道题。点击保存会写入当前题库。

也可以运行临时题库自测。请在新终端执行，或先停止应用。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

正常结果为 13 项测试通过，末尾显示 OK。损坏 PDF 的测试会输出读取警告。

### 排错

- **找不到 requirements.txt**　用 VS Code 打开解压后包含该文件的子文件夹。
- **No module named fastapi**　用第 2 步的解释器安装，按第 3 步启动，避免混用其他 Python。
- **WinError 10048**　端口已占用。检查是否已双击启动.bat，或其他终端已启动该项目。
- **ONNX Runtime DLL 加载失败**　检查使用的是 64 位 Python 3.12，安装 [Microsoft Visual C++ x64 运行库](https://aka.ms/vs/17/release/vc_redist.x64.exe) 后重开终端。
- **下载超时**　检查网络后重试 `.\.venv\Scripts\python.exe -m pip install --timeout 120 --retries 5 -r requirements.txt`。已经装好的依赖会复用。

## macOS / Linux

先安装带 venv 的 Python 3.12，在项目目录执行以下命令。部分 Linux 系统还需安装 libGL 和 glib。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip check
.venv/bin/python app.py
```
