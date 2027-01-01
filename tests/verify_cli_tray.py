"""Verify the zero-dependency ContextOS CLI and background tray daemon helpers."""

import contextlib
import io
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cli
import tray


def run_cli(*argv):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = cli.main(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


def verify_hotkey_parser():
    mods, vk, label = tray.parse_hotkey("ctrl+alt+k")
    assert mods == (tray.MOD_CONTROL | tray.MOD_ALT) and vk == ord("K") and label == "Ctrl+Alt+K"
    mods, vk, label = tray.parse_hotkey("shift+ctrl+space")
    assert mods == (tray.MOD_SHIFT | tray.MOD_CONTROL) and vk == 0x20 and label == "Shift+Ctrl+Space"
    mods, vk, label = tray.parse_hotkey("win+f9")
    assert mods == tray.MOD_WIN and vk == 0x78 and label == "Win+F9"
    for bad in ("", "k", "banana+k", "ctrl+unknown"):
        try:
            tray.parse_hotkey(bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Expected ValueError for {bad!r}")


def verify_cli_against_daemon(root):
    data_path = Path(root) / "state.json"
    daemon = tray.HelperDaemon(port=0, data_path=data_path)
    daemon.start()
    port = str(daemon.port)
    try:
        code, out, err = run_cli("--port", port, "--json", "status")
        assert code == 0, err
        status = json.loads(out)
        assert status["workspaces"] == 2 and status["origin"] == daemon.origin

        code, out, err = run_cli("--port", port, "--json", "list")
        assert code == 0, err
        workspaces = json.loads(out)
        assert {w["name"] for w in workspaces} == {"Vigilant", "DSA Lab"}

        state = cli.request_json(daemon.port, "/api/state")
        items = tray.switcher_items(state)
        assert any(i["workspace"] == "Vigilant" and i["has_snapshot"] for i in items)
        assert any(i["workspace"] == "DSA Lab" and not i["has_snapshot"] for i in items)

        code, out, err = run_cli("--port", port, "--json", "save", "Vigilant", "CLI check", "--wait")
        assert code == 0, err
        job = json.loads(out)
        assert job["status"] == "Saved"

        code, out, err = run_cli("--port", port, "--json", "restore", "Vigilant", "--preview", "--wait")
        assert code == 0, err
        preview = json.loads(out)
        assert preview["status"] == "Complete" and preview["preview"] is True

        export_file = Path(root) / "vigilant.ctxws.json"
        code, out, err = run_cli("--port", port, "--json", "export", "Vigilant", "--root", str(ROOT / "demo"), "--out", str(export_file))
        assert code == 0, err
        assert export_file.is_file()
        exported_info = json.loads(out)
        assert exported_info["relative_paths"] == 2

        # Importing without --confirm-root must fail cleanly.
        code, _, err = run_cli("--port", port, "import", str(export_file), "--name", "Vigilant CLI")
        assert code == 1 and "--confirm-root" in err

        relocated = Path(root) / "relocated-demo"
        shutil.copytree(ROOT / "demo", relocated)
        code, out, err = run_cli(
            "--port", port, "--json", "import", str(export_file),
            "--name", "Vigilant CLI", "--root", str(relocated), "--confirm-root",
        )
        assert code == 0, err
        imported = json.loads(out)
        assert imported["snapshots"] == 3

        code, out, err = run_cli("--port", port, "--json", "setup-check")
        assert code == 0, err
        assert json.loads(out)["summary"]["total"] >= 7

        code, out, err = run_cli("--port", port, "--json", "lab", "Vigilant")
        assert code == 0, err
        lab = json.loads(out)
        assert lab["avl"]["total_snapshots"] == 3 and lab["fifo"]["recent"][0]["name"] == "CLI check"

        code, out, _ = run_cli("--port", port, "lab", "Vigilant")
        assert code == 0 and "Heap order:" in out
    finally:
        daemon.stop()

    # Clean shutdown leaves session inactive (no false crash recovery prompt).
    session = json.loads(data_path.with_suffix(".session.json").read_text(encoding="utf-8"))
    assert session["active"] is False

    # Unreachable helper exits with code 2.
    code, _, err = run_cli("--port", port, "status")
    assert code == 2 and "not reachable" in err


with TemporaryDirectory() as directory:
    verify_hotkey_parser()
    verify_cli_against_daemon(str(Path(directory).resolve()))

print("Hotkey parser, HelperDaemon lifecycle, quick switcher items, and full CLI workflow passed.")
