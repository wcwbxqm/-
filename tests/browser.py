"""使用独立测试数据库运行的浏览器验收。需要开发工具 Playwright 和 Chromium。"""

import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright

if not globals().get("test_pid"):
    raise SystemExit("请运行 tests/check_browser.py，避免写入日常题库。")
out = Path("docs/screens")
out.mkdir(exist_ok=True)
with sync_playwright() as pw:
    b = pw.chromium.launch(
        executable_path=shutil.which("chromium"), args=["--no-sandbox"]
    )
    p = b.new_page(viewport={"width": 1370, "height": 865}, device_scale_factor=1)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("console", lambda e: print(e.text) if e.type == "error" else None)
    p.set_default_timeout(4500)

    def click(text):
        p.get_by_role("button", name=text, exact=True).first.click()

    def snap(name):
        p.wait_for_timeout(250)
        p.screenshot(path=out / (name + ".png"))

    p.goto("http://127.0.0.1:8787")
    p.wait_for_selector(".question")
    snap("home")
    p.set_viewport_size({"width": 390, "height": 830})
    snap("mobile")
    assert p.evaluate("document.body.scrollWidth<=innerWidth")
    p.set_viewport_size({"width": 1370, "height": 865})
    click("录入题目")
    p.fill("#raw", "1. 求 y=(3x+1)² 的导数。\n2. 求 y=7x² 的导数。")
    click("拆题并核对")
    p.wait_for_selector(".edit")
    assert p.locator(".edit").count() == 2
    assert p.locator(".edit textarea").nth(1).input_value()
    p.wait_for_timeout(750)
    snap("input")
    click("保存并查看溯源")
    p.wait_for_selector("dialog[open]")
    assert "幂函数求导" in p.locator("dialog .chain").inner_text()
    snap("trace")
    p.locator("dialog summary").click()
    assert "BM25" in p.locator("dialog details").inner_text()
    p.locator("dialog summary").click()
    click("关闭")
    click("今日复习")
    click("查看参考答案")
    assert "3x+1" in p.locator(".answer").inner_text()
    snap("answer")
    click("记得")
    p.wait_for_selector(".num.ok")
    click("明天")
    p.locator(".banner").filter(has_text="明天").wait_for()
    matches = p.locator("button.task").filter(has_text="复合函数求导")
    for i in range(matches.count()):
        matches.nth(i).click()
        if "3x+1" in p.locator(".question").inner_text():
            break
    assert "3x+1" in p.locator(".question").inner_text()
    snap("tomorrow")
    click("学习报告")
    p.wait_for_selector(".kpis")
    p.wait_for_timeout(4500)
    snap("report")
    click("复习设置")
    p.fill("#quota", "3")
    click("保存设置")
    p.wait_for_selector(".question")
    assert p.locator("button.task").count() == 2
    p.select_option("#sub", "物理")
    p.wait_for_selector(".question")
    assert p.locator("button.task").count() == 5
    assert not errors, errors
    b.close()
    print("Browser OK")
