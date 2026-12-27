"""Exercise the dashboard and helper with a temporary state file and mocked launches."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from http_bridge import ContextOS, ROOT
from contextos import Handler, ThreadingHTTPServer

sys.path.insert(0, str(ROOT / ".capture"))
from playwright.sync_api import sync_playwright

with TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
    origin = f"http://127.0.0.1:{server.server_port}"
    server.app = ContextOS(Path(tmp) / "ui.json", origin)
    Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as engine, patch("contextos.launch") as launch:
        browser = engine.chromium.launch(channel="chrome", args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 1230, "height": 900})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin)

        def click(action):
            page.locator(f'[data-action="{action}"]').first.click()

        def shot(name):
            if "--screens" in sys.argv:
                page.wait_for_timeout(350)
                page.screenshot(path=f"{name}.png")

        click("save")
        page.locator('[name="name"]').fill("Offline baseline")
        page.locator('[name="offline-file"]').first.check()
        page.locator("#dialog .select-trigger").last.click()
        page.get_by_role("option", name="Vigilant dashboard", exact=True).click()
        assert "Install Web Capture.cmd" not in page.locator("#dialog").inner_text()
        shot("save-offline")
        page.locator('#dialog button[type="submit"]').click()
        page.locator(".snapshot.selected", has_text="2/2 offline").wait_for(timeout=56000)
        page.locator('[data-tab="timeline"]').click()
        page.locator('.timeline-node [data-action="vault"]').first.click()
        page.locator(".vault-list").wait_for()
        assert page.locator(".vault-good").count() == 2
        shot("offline-recovery")
        pin = page.locator("#vault-pin")

        def toggle_pin(pinned):
            pin.scroll_into_view_if_needed()
            position = page.locator("dialog").evaluate("""d => [d.offsetHeight, d.scrollTop,
                d.querySelector('.vault-list').scrollTop, d.querySelector('#vault-pin').getBoundingClientRect().top]""")
            pin.click()
            page.get_by_text("Unpin previews" if pinned else "Pin previews", exact=True).wait_for()
            assert pin.get_attribute("aria-pressed") == str(pinned).lower()
            assert pin.evaluate("b => document.activeElement === b")
            assert page.locator("dialog").evaluate("""d => [d.offsetHeight, d.scrollTop,
                d.querySelector('.vault-list').scrollTop, d.querySelector('#vault-pin').getBoundingClientRect().top]""") == position

        toggle_pin(True)
        page.locator(".vault-meter summary").click()
        page.locator("#vault-limit").fill("2048")
        toggle_pin(False)
        assert page.locator(".vault-meter details").evaluate("el => el.open")
        assert page.locator("#vault-limit").input_value() == "2048"
        page.locator(".vault-meter summary").click()
        page.set_viewport_size({"width": 380, "height": 770})
        page.locator(".vault-list").evaluate("list => list.scrollTop = 60")
        toggle_pin(True)
        shot("offline-mobile")
        page.set_viewport_size({"width": 1230, "height": 900})
        click("close")
        click("theme")
        page.locator('.timeline-node [data-action="vault"]').first.click()
        page.get_by_text("Unpin previews", exact=True).wait_for()
        shot("offline-light")
        click("vault-copy")
        page.get_by_text("Saved a separate copy at", exact=False).wait_for()
        assert any(Path(tmp).glob("Recovered/*/*.pdf"))
        page.set_viewport_size({"width": 380, "height": 770})
        assert page.locator("dialog").evaluate("(d) => d.scrollWidth <= d.clientWidth")
        click("vault-go")
        page.locator(".restore-status", has_text="Complete").wait_for()
        assert page.locator(".step", has_text="Recovered").count() == 2
        assert launch.call_count == 3
        assert all(call.args[0]["kind"] != "tab" for call in launch.call_args_list)
        assert not errors, errors
        browser.close()
    server.shutdown()
print("Dashboard, offline save, pin, export, mobile layout and offline restore passed.")
