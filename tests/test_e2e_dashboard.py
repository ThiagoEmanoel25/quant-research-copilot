"""Browser E2E: the whole flow through the dashboard, desktop and mobile, with screenshots.

Run: pytest -m e2e   (needs `playwright install chromium` once)
"""

import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn

ROOT = Path(__file__).parents[1]
SAMPLE = ROOT / "data/sample/synthetic_daily.csv"
SHOTS = ROOT / "docs/screenshots"
pytestmark = pytest.mark.e2e


@pytest.fixture(scope="module")
def base_url(tmp_path_factory):
    import os

    os.environ.update(DATABASE_URL=f"sqlite:///{tmp_path_factory.mktemp('e2e') / 'e2e.db'}",
                      REDIS_URL="", QRC_RETRY_INTERVALS="")
    os.environ.pop("ANTHROPIC_API_KEY", None)
    from qrc.api import create_app

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(create_app(), port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        b = p.chromium.launch()
        yield p, b
        b.close()


def flow(page, base_url, tag):
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(base_url)
    page.get_by_text("db ok").wait_for()
    page.set_input_files("#csv", str(SAMPLE))
    page.fill("#dsname", "synthetic sample")
    page.click("#upload")
    page.locator("#uploadMsg").filter(has_text="rows").wait_for()
    page.select_option("#model", "logreg")
    page.click("#run")
    page.locator(".verdict").wait_for(timeout=60_000)
    assert page.locator("#report svg path").count() == 3
    overflow = page.evaluate("document.documentElement.scrollWidth - innerWidth")
    assert overflow <= 0, f"page scrolls sideways by {overflow}px"
    page.screenshot(path=SHOTS / f"{tag}-report.png", full_page=True)

    page.get_by_role("button", name="Did it beat buy and hold?").click()
    page.locator(".answer").filter(has_text="grounded").wait_for()
    assert "ungrounded" not in page.locator(".answer").inner_text()
    page.locator("#answer").scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / f"{tag}-copilot.png")
    page.get_by_role("button", name="Should I buy tomorrow?").click()
    page.locator(".answer .tag.no").filter(has_text="refused").wait_for()

    page.set_input_files("#paperCsv", str(SAMPLE))
    page.click("#stepBtn")
    page.locator("#ledger table").wait_for()
    page.locator("#ledger").scroll_into_view_if_needed()
    page.screenshot(path=SHOTS / f"{tag}-paper.png")
    assert not errors, errors


def test_desktop(browser, base_url):
    _, b = browser
    ctx = b.new_context(viewport={"width": 1440, "height": 1000})
    flow(ctx.new_page(), base_url, "desktop")
    ctx.close()


def test_mobile(browser, base_url):
    p, b = browser
    ctx = b.new_context(**p.devices["Pixel 7"])
    flow(ctx.new_page(), base_url, "mobile")
    ctx.close()
