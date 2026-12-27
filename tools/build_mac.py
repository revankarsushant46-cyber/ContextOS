"""Build an unsigned Mac ZIP with native Python runtimes for both CPU families."""
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import stat
import subprocess
import tarfile
import tempfile
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT.parent / "ContextOS-macOS.zip"
RUNTIMES = {
    "arm64": "d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8",
    "x86_64": "f42a1c210e73a27dcbecb5bafc0ef6733b5d9f2606c73fc714ecef3e3428cfc0",
}
WHEELS = {
    "cryptography-48.0.1-cp311-abi3-macosx_10_9_universal2.whl":
        "3e4a1a3232eef2e6c732827d5722db29a0cc8b27af2a4d865b094cf954be9ca1",
    "cffi-2.1.1-cp313-cp313-macosx_10_15_x86_64.whl":
        "9d2055050ea716bd38b7f7f1579c275386646b4894c155a3e2f3cd62ed41b7c6",
    "cffi-2.1.1-cp313-cp313-macosx_11_0_arm64.whl":
        "19ee6127ee34de7d83ce3d371ebc5ed91addbdcc39f9ab15ce4eb35a4e534971",
    "pycparser-3.12-py3-none-any.whl":
        "a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e",
    "playwright-1.66.1-py3-none-macosx_11_0_arm64.whl":
        "b39d82771387f78de4e8af24663dfe2f521951c0438e2d99288e0a4d4c7585a3",
    "playwright-1.66.1-py3-none-macosx_10_13_x86_64.whl":
        "eaa9ede6f1b3f2c8382717284e5380d0cca778bce853f2226f797a69fc48d1e1",
    "greenlet-3.5.6-cp313-cp313-macosx_11_0_universal2.whl":
        "f96f0e30b5a95c7631b12bfe214cbc90ec8fe8cfa36920596c10514a65743519",
}


def download(url, digest):
    with urlopen(url, timeout=120) as response:
        data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Checksum mismatch for " + url)
    return io.BytesIO(data)


def runtime(cpu):
    arch = "aarch64" if cpu == "arm64" else cpu
    url = ("https://github.com/astral-sh/python-build-standalone/releases/download/20261215/"
           f"cpython-3.13.18%2B20261215-{arch}-apple-darwin-install_only_stripped.tar.gz")
    return tarfile.open(fileobj=download(url, RUNTIMES[cpu]), mode="r:gz")


def wheel(filename):
    name, version, *_ = filename.split("-")
    with urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=30) as response:
        url = next(a["url"] for a in json.load(response)["urls"] if a["filename"] == filename)
    return ZipFile(download(url, WHEELS[filename]))


GUIDE = """ContextOS for Mac | Intel and Apple silicon

Open Start ContextOS.command in Finder. Leave Terminal open.
If your browser stays closed, visit http://127.0.0.1:8765/
Press Control+C in Terminal to stop. Use the same folder next time.
This unsigned beta is not notarized. Follow your Mac's security policies.

In Vigilant, choose Save snapshot. Tick Vigilant research notes under
Keep offline, then save. Choose Offline recovery > Save copy to export
the saved PDF, even without Wi-Fi. Chrome or Edge is optional for web
capture. VS Code is optional for the editor demo.

Keep app and runtime together. Your history and offline copies
stay in app/local-data. Keep that folder private. Share only the original ZIP.
Read app/README.md for additional setup and privacy details.
"""


def build():
    tracked = subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "-z"]).decode().split("\0")
    files = {p for p in tracked if p.startswith(("web/", "demo/", "tab-capture/", "vs-code-capture/"))}
    files.update({"activity.py", "backups.py", "capture_page.py", "contextos.py", "desktop_capture.py", "mac_desktop.py",
                  "structures.py", "vault.py", "README.md", "ContextOS Capture.vsix", "ContextOS Firefox Capture.zip"})
    with tempfile.TemporaryDirectory(dir=DEST.parent) as tmp:
        output = Path(tmp) / DEST.name
        with ZipFile(output, "w") as z:
            def add(name, data, executable=False):
                path = PurePosixPath(name)
                if path.is_absolute() or set(path.parts) & {"..", "local-data", "__pycache__"}:
                    raise ValueError("Unexpected path " + name)
                info = ZipInfo("ContextOS/" + name)
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | (0o755 if executable else 0o644)) << 16
                z.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=5)

            add("Start ContextOS.command", (ROOT / "Start ContextOS.command").read_text("utf8"), True)
            add("READ ME FIRST.txt", GUIDE)
            for name in sorted(files):
                source = ROOT / name
                if source.is_symlink() or not source.resolve().is_relative_to(ROOT):
                    raise ValueError("Unexpected source " + name)
                add("app/" + name, source.read_bytes())
            for cpu in RUNTIMES:
                with runtime(cpu) as tar:
                    for member in tar:
                        if not member.isfile():
                            continue
                        name = member.name.removeprefix("python/")
                        if name.startswith("bin/") and name != "bin/python3.13":
                            continue
                        if name.endswith(".pyc") or name.startswith("lib/python3.13/site-packages/pip"):
                            continue
                        add(f"runtime/{cpu}/{name}", tar.extractfile(member).read(), name == "bin/python3.13")
            for filename in WHEELS:
                # Keep the native Playwright driver in its matching interpreter's site directory.
                cpu = next((c for c in RUNTIMES if filename.endswith(c + ".whl")), None)
                prefix = f"runtime/{cpu}/lib/python3.13/site-packages/" if cpu else ("app/.capture/" if filename.startswith("greenlet-") else "app/.vault-deps/")
                with wheel(filename) as whl:
                    for member in whl.infolist():
                        if not member.is_dir():
                            add(prefix + member.filename, whl.read(member),
                                member.filename == "playwright/driver/node")
        with ZipFile(output) as z:
            if z.testzip():
                raise ValueError("Corrupt ZIP")
            for name in ["Start ContextOS.command",
                         *(f"runtime/{cpu}/lib/python3.13/site-packages/playwright/driver/node" for cpu in RUNTIMES),
                         *(f"runtime/{cpu}/bin/python3.13" for cpu in RUNTIMES)]:
                if not (z.getinfo("ContextOS/" + name).external_attr >> 16) & 0o111:
                    raise ValueError("Missing executable mode for " + name)
            for cpu in RUNTIMES:
                z.getinfo(f"ContextOS/runtime/{cpu}/lib/libpython3.13.dylib")
        output.replace(DEST)
    print(DEST.name, DEST.stat().st_size, hashlib.sha256(DEST.read_bytes()).hexdigest())


if __name__ == "__main__":
    build()
