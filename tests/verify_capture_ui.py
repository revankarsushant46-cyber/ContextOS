"""Regression checks for incremental capture, privacy and manual folder selection."""
from copy import deepcopy
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest.mock import patch

from http_bridge import ContextOS, ROOT
from contextos import Handler, ThreadingHTTPServer
from desktop_capture import APP_PREFIX

sys.path.insert(0, str(ROOT / ".capture"))
from playwright.sync_api import sync_playwright

apps = [
    {"app": "WhatsApp Beta", "title": "Private chat", "path": APP_PREFIX + "Test.Beta_123456789abcd!App"},
    {"app": "ChatGPT", "title": "Private conversation", "path": APP_PREFIX + "Test.ChatGPT_123456789abcd!App"},
]
gate = Event()


def slow_explorer():
    gate.wait(5)
    raise OSError("File Explorer did not respond in time.")


with TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
    origin = f"http://127.0.0.1:{server.server_port}"
    server.app = app = ContextOS(Path(tmp) / "ui.json", origin)
    other = deepcopy(app.projects[1])
    Thread(target=server.serve_forever, daemon=True).start()
    with (sync_playwright() as engine,
          patch("contextos.registered_app", return_value=True),
          patch.object(app.desktop, "open_windows", return_value=apps + apps),
          patch("contextos.explorer_locations", side_effect=slow_explorer),
          patch("contextos.pick_local_file", return_value=tmp)):
        browser = engine.chromium.launch(channel="chrome", args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 1120, "height": 830})
        page.set_default_timeout(8500)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin)

        def click(name):
            page.locator(f'[data-action="{name}"]').first.click()

        def shot(name):
            if "--screens" in sys.argv:
                page.wait_for_timeout(300)
                page.screenshot(path=f"{name}.png")

        button = page.locator(".vault-entry")
        button.wait_for()
        assert button.evaluate("b => b.tagName === 'BUTTON' && b.clientWidth >= b.scrollWidth")
        shot("dashboard-recovery")
        button.focus()
        page.keyboard.press("Enter")
        page.locator("#vault-pin").wait_for()
        click("close")
        click("capture-windows")
        page.get_by_text("WhatsApp Beta", exact=True).wait_for()
        assert "Private" not in page.locator("dialog").inner_text()
        assert page.locator(".capture-item").count() == 2
        click("select-captured")
        assert "Scanning" in page.locator('[data-scan="capture-explorer"]').inner_text()
        page.locator(".capture-error").wait_for()
        gate.set()
        page.get_by_role("button", name="Refresh File Explorer").click()
        page.locator(".capture-error").wait_for()
        assert page.locator(".capture-item input:checked").count() == 2
        click("pick-folder")
        page.get_by_text("3 selected").wait_for()
        shot("capture-upgraded")
        page.set_viewport_size({"width": 375, "height": 780})
        assert page.locator("dialog").evaluate("d => d.scrollWidth <= d.clientWidth")
        shot("capture-small")
        for attempt in range(2):
            if attempt:
                click("capture-windows")
                page.locator(".capture-item").first.wait_for()
                click("select-captured")
                click("pick-folder")
                page.get_by_text("3 selected").wait_for()
            page.get_by_role("button", name="Add selected resources").click()
            page.locator("dialog").wait_for(state="hidden")
            assert len(app.projects[0]["resources"]) == 9
            assert app.projects[1] == other
        assert "Private" not in app.data_path.read_text(encoding="utf8")
        page.set_viewport_size({"width": 1120, "height": 830})
        # Simulate a moved original using the disposable in-memory fixture.
        snapshot = app.projects[0]["snapshots"][-1]
        snapshot["resources"][-2]["target"] = str(Path(tmp) / "gone.pdf")
        with patch("contextos.launch", side_effect=[None, OSError("Test unavailable"), None, None, None, None]) as launch:
            click("preview")
            page.get_by_text("Preview · 1 missing").wait_for()
            assert not launch.called
            shot("restore-check")
            click("restore-available")
            page.get_by_text("Restore · 1 failed").wait_for()
            assert launch.call_count == 5
            click("retry-restore")
            page.get_by_text("Restore · Complete").wait_for()
            assert launch.call_count == 6
            assert launch.call_args_list[1] == launch.call_args_list[-1]
        with patch("contextos.launch") as launch:
            click("restore")
            click("stop-restore")
            page.get_by_text("Restore · Stopped").wait_for()
            assert 0 < launch.call_count < 6
            click("retry-restore")
            page.get_by_text("Restore · Complete").wait_for()
            assert [row.args[0]["priority"] for row in launch.call_args_list] == [100, 90, 65, 55, 45, 30]
        assert not errors, errors
        browser.close()
    server.shutdown()
print("Recovery button, five-second delayed Explorer, independent refresh, private app names, manual folders and deduplication passed.")
