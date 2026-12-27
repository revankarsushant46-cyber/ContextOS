"""Assemble a clean Windows x64 tester ZIP from an installed CPython and local capture wheels."""
from pathlib import Path
import platform
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
PYTHON = Path(sys.base_prefix)
CAPTURE = ROOT / ".capture"
DEST = ROOT.parent / "ContextOS-Windows-x64.zip"

LAUNCHER = r"""@echo off
setlocal
cd /d "%~dp0"
title ContextOS - local workspace
if not exist "runtime\python.exe" goto incomplete
if not exist "app\contextos.py" goto incomplete
set "TCL_LIBRARY=%~dp0runtime\tcl\tcl8.6"
set "TK_LIBRARY=%~dp0runtime\tcl\tk8.6"
echo Starting ContextOS. Keep this window open while using the dashboard.
echo If the browser does not open, visit http://127.0.0.1:8765/
echo Press Ctrl+C here when you are finished.
echo.
"runtime\python.exe" -B "app\contextos.py" --open
if errorlevel 1 (
    echo.
    echo Check that you extracted the complete folder and closed other ContextOS helpers.
    pause
    exit /b 1
)
exit /b 0
:incomplete
echo Choose Extract All on the ZIP first. Keep the runtime and app folders with this launcher.
pause
exit /b 1
"""

GUIDE = r"""ContextOS  |  Windows x64 test build

Get started
1. Right-click the ZIP and choose Extract All. Use a short, writable local folder.
2. Open the extracted ContextOS folder and double-click Start ContextOS.cmd.
3. Keep the console open. If needed, visit http://127.0.0.1:8765/ in a browser.
   Press Ctrl+C in the console to stop. Run the same launcher next time.

Try the two-minute demo
1. In Vigilant, open Time Machine. Look for the extra Release notes tab.
2. Return to Working copy. Click Save snapshot and name it First test.
3. Under Keep offline, tick Vigilant research notes. Optionally select
   Vigilant dashboard as the page if you have Edge or Chrome installed.
4. Save and wait for 1/1 offline (file only) or 2/2 offline (file and page).
5. Click Offline recovery. Select Save copy next to the research notes.
   Click Recovered files and open the exported PDF. This works offline.
6. Try Preview to check the launch order. Restore and Recover offline
   can open desktop apps. VS Code is optional for the editor example.

What to report
Did the dashboard open? Did the PDF recover? Did Open windows find your apps?
If something went wrong, share the step and error text. Hide personal paths,
window titles, keys and private tabs in screenshots.

Privacy and setup
No Python, API key, administrator setup or browser extension is needed for the demo.
Use sample data first. Your local history, exports and offline file copies
live in app\local-data. Keep that folder private. Share only the untouched ZIP.
The local vault does not protect against drive failure. Use a separate backup.
This is an unsigned test build. Follow your device's security policies.

Python and Playwright are bundled. Keep app and runtime together. For the
optional browser and editor extensions, see app\README.md. Skip its Python and
Playwright installation instructions for this portable package.
"""


def build():
    if sys.platform != "win32" or platform.machine().lower() not in {"amd64", "x86_64"}:
        raise SystemExit("Build on Windows x64.")
    version = f"python{sys.version_info.major}{sys.version_info.minor}"
    tracked = subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "-z"]).decode().split("\0")
    files = {name for name in tracked if name.startswith(("web/", "demo/", "tab-capture/", "vs-code-capture/"))}
    files.update({"activity.py", "backups.py", "capture_page.py", "contextos.py", "desktop_capture.py", "mac_desktop.py", "structures.py",
                  "vault.py", "web/vault.js", "README.md", "ContextOS Capture.vsix", "ContextOS Firefox Capture.zip"})
    with ZipFile(DEST.with_suffix(".tmp"), "w", ZIP_DEFLATED, compresslevel=5) as package:
        def write(path, name):
            if path.is_symlink() or path.resolve().is_relative_to((ROOT / "local-data").resolve()):
                raise ValueError(f"Unexpected source: {path.name}")
            package.write(path, "ContextOS/" + name)

        def content(name, value):
            package.writestr("ContextOS/" + name, value.replace("\n", "\r\n"))

        content("Start ContextOS.cmd", LAUNCHER)
        content("READ ME FIRST.txt", GUIDE)
        content("runtime/" + version + "._pth", ".\nLib\nDLLs\n..\\app\n..\\app\\.capture\n")
        for name in sorted(files):
            write(ROOT / name, "app/" + name)
        for name in ["python.exe", version + ".dll", "python3.dll", "vcruntime140.dll",
                     "vcruntime140_1.dll", "LICENSE.txt"]:
            write(PYTHON / name, "runtime/" + name)
        for path in sorted((PYTHON / "DLLs").iterdir()):
            if path.suffix in {".dll", ".pyd"} and not path.name.startswith(("_test", "_ctypes_test")):
                write(path, "runtime/DLLs/" + path.name)
        for path in sorted((PYTHON / "Lib").rglob("*.py")):
            rel = path.relative_to(PYTHON)
            if not set(rel.parts) & {"test", "tests", "site-packages", "ensurepip", "idlelib", "venv", "turtledemo"}:
                write(path, "runtime/" + rel.as_posix())
        for folder in ("tcl8", "tcl8.6", "tk8.6"):
            for path in sorted((PYTHON / "tcl" / folder).rglob("*")):
                if path.is_file() and "demos" not in path.parts:
                    write(path, "runtime/" + path.relative_to(PYTHON).as_posix())
        deps = ROOT / ".vault-deps"
        if not (deps / "cryptography").is_dir():
            raise RuntimeError("Install the vault dependencies before packaging.")
        for path in sorted(deps.rglob("*")):
            rel = path.relative_to(deps)
            if (path.is_file() and rel.parts[0].startswith(("cryptography", "cffi", "_cffi_backend", "pycparser"))
                    and "__pycache__" not in rel.parts and path.suffix != ".pyc"):
                write(path, "app/.vault-deps/" + rel.as_posix())
        for path in sorted(CAPTURE.rglob("*")):
            rel = path.relative_to(CAPTURE)
            if not path.is_file() or set(rel.parts) & {"tests", "__pycache__", "bin"}:
                continue
            if (rel.parts[0] == "playwright" or "licenses" in rel.parts
                    or (rel.parts[0] == "greenlet" and path.suffix in {".pyd", ".py"})):
                write(path, "app/.capture/" + rel.as_posix())
    with ZipFile(DEST.with_suffix(".tmp")) as archive:
        if archive.testzip() or any("local-data" in path or path.endswith(".pyc") for path in archive.namelist()):
            raise ValueError("Package validation failed")
    DEST.with_suffix(".tmp").replace(DEST)
    print(DEST.name, DEST.stat().st_size, "bytes")


if __name__ == "__main__":
    build()
