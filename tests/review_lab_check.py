"""Read-only desktop and mobile checks on the populated local dashboard."""

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

folder = Path(sys.argv[1])
folder.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    br = p.chromium.launch(
        headless=True,
        executable_path="C:/Program Files/Google/Chrome/Application/chrome.exe",
        args=["--enable-unsafe-swiftshader"],
    )
    pg = br.new_page(viewport={"width": 1440, "height": 980}, reduced_motion="reduce")
    pg.set_default_timeout(50000)
    errors = []
    pg.on("pageerror", lambda error: errors.append(error.name))
    pg.goto("http://localhost:5174/", wait_until="domcontentloaded")
    pg.wait_for_selector(".rt-view")
    pg.wait_for_selector(".rt-refresh:not([disabled])", timeout=100000)
    nav = pg.locator('nav[aria-label="Main navigation"]')

    def tab(title):
        nav.get_by_role("button", name=title, exact=True).click()
        pg.wait_for_timeout(400)

    def widths():
        for w in (390, 1440):
            pg.set_viewport_size({"width": w, "height": 980})
            pg.wait_for_timeout(400)
            assert pg.evaluate("document.documentElement.scrollWidth") <= w, w

    tab("IOC explorer")
    evidence = pg.get_by_label("IOC enrichment")
    evidence.get_by_text("AbuseIPDB", exact=True).wait_for()
    for item in ("GreyNoise", "VirusTotal", "AlienVault OTX", "RIPEstat", "Spamhaus DROP"):
        assert evidence.get_by_text(item, exact=True).count()
    evidence.get_by_text("Refresh evidence", exact=True).click()
    evidence.get_by_text("Public URL", exact=True).click()
    assert evidence.get_by_text("URLhaus", exact=True).count()
    assert evidence.get_by_text("IPQS", exact=True).count()
    evidence.get_by_text("Public IP", exact=True).click()
    evidence.get_by_label("Observable").fill("127.0.0.1")
    evidence.get_by_text("Check provider evidence", exact=True).click()
    evidence.get_by_role("alert").wait_for()
    assert "public" in evidence.get_by_role("alert").inner_text()
    widths()
    print("Provider evidence, URL mode and private IP block verified")
    tab("AI decisions")
    panel = pg.get_by_label("AI decision comparison")
    panel.locator(".rx-case").nth(1).wait_for()
    assert pg.get_by_label("Presentation mode").is_checked()
    assert "Telegram verified membership" in panel.inner_text()
    assert "No join requested" in panel.inner_text()
    assert "@" not in panel.inner_text()
    assert panel.locator(".rx-pred").count() >= 3
    panel.screenshot(path=str(folder / "ai-decisions.png"))
    panel.get_by_text("Next comparison", exact=False).click()
    story = pg.get_by_label("Social model training")
    assert "9,229" in story.inner_text() and "1,391" in story.inner_text()
    story.screenshot(path=str(folder / "model.png"))
    widths()
    print("Decision reasons, masking, comparison and training verified")
    tab("Priority scoring")
    queue = pg.get_by_label("Signal priority")
    queue.locator(".rx-row").first.wait_for()
    for label in ("Instagram", "Facebook", "X", "Reddit", "Telegram"):
        queue.get_by_label("Review platform").select_option(label=label)
        print(label, queue.locator(".rx-head small").inner_text())
        assert queue.locator(".rx-row").count() > 0
        if label in ("Instagram", "X", "Facebook"):
            assert "Search index" in queue.locator(".rx-row").first.inner_text()
    queue.locator(".rx-row").first.click()
    pg.locator('[role="dialog"] .rx-reasons').wait_for()
    pg.keyboard.press("Escape")
    pg.locator('[role="dialog"]').wait_for(state="hidden")
    widths()
    print("Priority drilldown and provenance verified")
    tab("Noise filtering")
    noise = pg.get_by_label("Noise decisions")
    for flag in ("Repeat", "Low relevance"):
        noise.locator(".rx-filter button").filter(has_text=flag).first.click()
        assert noise.locator(".rx-row").count()
        print(
            flag, noise.locator(".rx-filter button[aria-pressed=true] b").inner_text()
        )
    news = pg.get_by_label("Saved news scoring")
    assert news.locator("tbody tr").count() >= 5
    capture_css = ".rt-topbar,.rt-scroll-progress {visibility:hidden!important}"
    news.screenshot(style=capture_css, path=str(folder / "saved-news.png"))
    pairs = pg.get_by_label("Synthetic import")
    assert "5,000 pairs" in pairs.inner_text()
    assert pairs.get_by_text("Template AI", exact=True).is_visible()
    pairs.screenshot(style=capture_css, path=str(folder / "import.png"))
    pairs.get_by_text("Next", exact=True).click()
    assert pairs.locator("tbody td").first.inner_text() == "#11"
    pairs.locator(".rx-filter button").filter(has_text="Check mapping").click()
    assert pairs.locator("tbody tr").count() == 1
    widths()
    print("Noise, history and imported pair pagination verified")
    tab("Model evaluation")
    pg.get_by_text("Social v13 (18)", exact=True).click()
    comparisons = pg.get_by_label("Validation comparisons")
    assert comparisons.locator("tbody tr").count() == 18
    assert "86.91%" in comparisons.locator("tbody tr").first.inner_text()
    pg.set_viewport_size({"width": 1800, "height": 1600})
    pg.locator(".ax-block").first.screenshot(
        style=capture_css + " .ax-scroll{max-height:none!important}",
        path=str(folder / "experiments.png"),
    )
    print("All 18 v13 rows verified")
    pg.get_by_text("Social v14 (7)",exact=True).click()
    assert comparisons.locator("tbody tr").count() == 7
    pg.get_by_text("Social v14.1 (15)",exact=True).click()
    assert comparisons.locator("tbody tr").count() == 15
    assert "Three classes" in comparisons.inner_text()
    pg.locator(".ax-block").first.screenshot(
        style=capture_css + " .ax-scroll{max-height:none!important}",
        path=str(folder / "fresh.png"),
    )
    print("All 22 Telegram comparisons verified")
    assert not errors, errors
    print(json.dumps({"javascript_errors": len(errors)}))
    br.close()
