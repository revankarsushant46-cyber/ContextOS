"""Native desktop app shell for ContextOS (pywebview + chromeless browser fallback).

How a Python web app becomes a real desktop app (4 layers):
1. HelperDaemon runs your local HTTP API on a free loopback port (127.0.0.1:PORT).
2. pywebview wraps the OS built-in browser engine (Edge WebView2 on Windows,
   WKWebView on macOS) in a real native window with your icon and title bar.
3. If pywebview isn't installed (or --browser-app is passed), we fall back cleanly
   to Edge/Chrome's chromeless `--app=URL` window mode (no tabs or address bar).
4. Closing the window cleanly shuts down the helper so no orphan process remains.

Run in dev (instant reload, no rebuild needed):
    .\\.venv\\Scripts\\python.exe desktop_app.py

Build standalone executable (one command):
    .\\.venv\\Scripts\\python.exe tools/build_desktop.py
"""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from contextos import DATA_ROOT, FROZEN, ROOT
from tray import HelperDaemon


def default_data_path(portable=False):
    """Choose where user workspaces, snapshots, and the vault are saved.

    - Dev runs (from source) reuse `<repo>/local-data/workspaces.json`.
    - Packaged runs store data in `%LOCALAPPDATA%\\ContextOS` on Windows
      (or `~/Library/Application Support/ContextOS` on macOS) so updating
      or replacing `ContextOS.exe` never deletes user data.
    - Pass `--portable` to keep data beside the executable instead.
    """
    if not FROZEN or portable:
        return DATA_ROOT / "local-data" / "workspaces.json"
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "ContextOS" / "workspaces.json"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ContextOS" / "workspaces.json"
    base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "contextos" / "workspaces.json"


def find_app_browser():
    """Locate Edge or Chrome for the zero-install `--app` window fallback."""
    if sys.platform == "win32":
        candidates = [
            Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("ProgramFiles", "")) / "Microsoft/Edge/Application/msedge.exe",
            Path(os.environ.get("ProgramFiles", "")) / "Google/Chrome/Application/chrome.exe",
            Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
        ]
        for path in candidates:
            if path.is_file():
                return str(path)
    for name in ("msedge", "google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


def launch_browser_app(url):
    """Open the dashboard in a chromeless standalone browser window and wait until closed."""
    binary = find_app_browser()
    if not binary:
        import webbrowser
        print(f"No Edge/Chrome found for --app mode; opening {url} in default browser.")
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            return
    proc = subprocess.Popen([binary, f"--app={url}", "--new-window"])
    try:
        proc.wait()
    except KeyboardInterrupt:
        proc.terminate()


def launch_pywebview(url):
    """Open ContextOS inside a native OS WebView window (WebView2 / WKWebView)."""
    import webview  # Imported lazily so `--browser-app` works without pywebview installed.

    icon_path = ROOT / "web" / "contextos.ico"
    window_kwargs = {
        "title": "ContextOS",
        "url": url,
        "width": 1360,
        "height": 860,
        "min_size": (920, 620),
        "background_color": "#050505",  # Matches dark theme so there is no white startup flash.
        "text_select": True,
    }
    webview.create_window(**window_kwargs)

    # On Windows, WebView2 gives Chromium-grade rendering with zero Electron bundle overhead.
    start_kwargs = {"debug": False, "private_mode": False}
    if icon_path.is_file():
        start_kwargs["icon"] = str(icon_path)
    try:
        webview.start(**start_kwargs)
    except TypeError:
        # Older pywebview builds omit `icon` on start(); retry cleanly without it.
        start_kwargs.pop("icon", None)
        webview.start(**start_kwargs)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Launch ContextOS as a native desktop app.")
    parser.add_argument("--port", type=int, default=0, help="Loopback port (0 picks a free port automatically).")
    parser.add_argument("--data", type=Path, default=None, help="Custom path to workspaces.json.")
    parser.add_argument("--portable", action="store_true", help="Store local-data beside the app executable.")
    parser.add_argument("--browser-app", action="store_true", help="Force Edge/Chrome --app window mode instead of pywebview.")
    parser.add_argument("--url-only", action="store_true", help="Start helper, print URL, wait for Ctrl+C (headless test mode).")
    args = parser.parse_args(argv)

    data_path = args.data if args.data else default_data_path(portable=args.portable)
    data_path.parent.mkdir(parents=True, exist_ok=True)

    # Layer 1: start the local ContextOS API + background backup worker on 127.0.0.1.
    daemon = HelperDaemon(port=args.port, data_path=data_path)
    origin = daemon.start()
    print(f"ContextOS app helper ready at {origin} (data: {data_path})", flush=True)

    try:
        if args.url_only:
            while True:
                time.sleep(0.5)
        elif args.browser_app:
            launch_browser_app(origin)
        else:
            try:
                launch_pywebview(origin)
            except ImportError:
                print("pywebview not installed — falling back to chromeless browser app mode.")
                launch_browser_app(origin)
    except KeyboardInterrupt:
        pass
    finally:
        # Layer 4: clean shutdown clears session active flag so next launch won't show crash recovery.
        daemon.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
