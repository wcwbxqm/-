"""按明确清单打包源码。不会递归扫描工作区、数据目录或本地配置。"""

from datetime import datetime
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "dist"
FILES = [
    "README.md",
    "启动.bat",
    "启动局域网.bat",
    "run.py",
    ".gitignore",
    ".env.example",
    "requirements.txt",
    "requirements-import.txt",
    "requirements-ocr.txt",
    "requirements-formula.txt",
    "requirements-semantic.txt",
    "web/index.html",
    "web/theme.js",
    "web/app.js",
    "web/study.js",
    "web/courses.js",
    "web/courses.css",
    "tests/test_courses.py",
    "web/study.css",
    "docs/个人复习.md",
    "tests/test_study.py",
    "web/diagnostics.js",
    "web/diagnostics.css",
    "web/rubric.js",
    "web/rubric.css",
    "docs/错因验证.md",
    "docs/文本评分.md",
    "scripts/evaluate_diagnostics.py",
    "tests/test_diagnostics.py",
    "tests/test_family_llm.py",
    "tests/test_verification.py",
    "tests/test_rubric_llm.py",
    "web/styles.css",
    "docs/局限与整改.md",
    "docs/公开题库自查.json",
    "docs/合成数据说明.md",
    "docs/检索消融.md",
    "docs/答辩十问.md",
    "scripts/prepare_models.py",
    "scripts/download_semantic_model.py",
    "scripts/evaluate.py",
    "scripts/selftest.py",
    "scripts/simulate_long_use.py",
    "scripts/seed_long_term_usage.py",
    "scripts/package_release.py",
    "复习计划自检.py",
    "scripts/generate_synthetic_dataset.py",
    "scripts/evaluate_synthetic_dataset.py",
    "scripts/calibrate_trace_temperature.py",
    "scripts/ablation_retrieval.py",
    "scripts/test_extensions.py",
    "tests/fixtures/fraction.png",
    "tests/test_revision.py",
    "tests/test_auto_kp.py",
    "data/demo_images/q1_quadratic.png",
    "cuoti/resources/distributed_computing_2026.json",
    "cuoti/resources/computer_graphics_2026.json",
    "cuoti/resources/LICENSE.zh_vectors",
    "cuoti/resources/zh_vectors.npz",
    "cuoti/resources/README.md",
]
OPTIONAL_FILES = [
    "data/results.json",
    "data/trace_calibration.json",
    "data/retrieval_ablation.json",
]
MODULES = ["__init__", "app", "access", "ai_api", "bench"]
CORE = [
    "__init__",
    "bm25",
    "config",
    "counterexamples",
    "diagnostics",
    "db",
    "embed",
    "entry",
    "family_llm",
    "importer",
    "kg",
    "llm",
    "llm_cache",
    "ocr",
    "personal",
    "plan",
    "materials",
    "study",
    "study_api",
    "courses",
    "quality",
    "question_gen",
    "report",
    "retrieve",
    "rubric_llm",
    "scheduler",
    "secret_store",
    "seed_cs",
    "seed_kg",
    "semantic",
    "static_vectors",
    "text",
    "trace",
    "understand",
    "verification",
    "webkb",
]


def members():
    for name in [*FILES, *(f"cuoti/{m}.py" for m in MODULES), *(f"cuoti/core/{m}.py" for m in CORE)]:
        path = ROOT / name
        if not path.is_file() or path.resolve() != path:
            raise ValueError("缺失或链接文件 " + name)
        yield name
    for name in OPTIONAL_FILES:
        path = ROOT / name
        if path.is_file() and path.resolve() == path:
            yield name


def main():
    names = list(members())
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    archive = OUT_DIR / datetime.now().strftime("cuoti-trace-%Y%m%d-%H%M%S.zip")
    with ZipFile(archive, "x", ZIP_DEFLATED) as z:
        for name in names:
            z.write(ROOT / name, "cuoti-trace/" + name)
    print(archive)


if __name__ == "__main__":
    main()
