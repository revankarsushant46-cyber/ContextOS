"""One-command desktop app builder for ContextOS (icon generation + PyInstaller).

Produces:
    dist/ContextOS/ContextOS.exe   (Windows, --onedir for instant startup)
    dist/ContextOS/ContextOS       (macOS / Linux)

Run from the repository root:
    .\\.venv\\Scripts\\python.exe tools/build_desktop.py

Tip: Re-run this single command whenever you want to ship a fresh executable.
Never bundles `local-data/`, `.env*`, `.dpapi`, or `.pairing` files.
"""

import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = ROOT / "web"
DEMO_DIR = ROOT / "demo"
ICON_SRC = WEB_DIR / "logo-dark.png"
ICON_OUT = WEB_DIR / "contextos.ico"
DIST_DIR = ROOT / "dist"
BUILD_DIR = ROOT / "build"


def build_icon():
    """Convert transparent PNG logo into a crisp multi-size Windows .ico file."""
    from PIL import Image

    if not ICON_SRC.is_file():
        raise SystemExit(f"Missing logo source: {ICON_SRC}")
    img = Image.open(ICON_SRC).convert("RGBA")
    # Center the symbol inside a square canvas so the taskbar icon never stretches.
    side = max(img.size)
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    square.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    square.save(ICON_OUT, format="ICO", sizes=sizes)
    print(f"Generated icon: {ICON_OUT} ({ICON_OUT.stat().st_size:,} bytes)")
    return ICON_OUT


def dir_size_mb(path):
    total = sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    return total / (1024 * 1024)


def file_sha256(path):
    h = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def build_app(clean=False, icon_only=False):
    icon = build_icon()
    if icon_only:
        return 0

    if clean:
        shutil.rmtree(DIST_DIR, ignore_errors=True)
        shutil.rmtree(BUILD_DIR, ignore_errors=True)

    # PyInstaller uses ';' on Windows and ':' on macOS/Linux for --add-data.
    sep = ";" if os.name == "nt" else ":"
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--onedir",
        "--windowed",           # Hides the terminal window on Windows (--noconsole).
        "--name", "ContextOS",
        "--icon", str(icon),
        "--add-data", f"{WEB_DIR}{sep}web",
        "--add-data", f"{DEMO_DIR}{sep}demo",
        "--collect-all", "webview",
        "--hidden-import", "cryptography.fernet",
        "--hidden-import", "cryptography.hazmat.primitives.kdf.scrypt",
        "--hidden-import", "sqlite3",
        "--distpath", str(DIST_DIR),
        "--workpath", str(BUILD_DIR),
        "--specpath", str(BUILD_DIR),
        str(ROOT / "desktop_app.py"),
    ]
    print("Running PyInstaller:", " ".join(cmd))
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        raise SystemExit(result.returncode)

    exe_name = "ContextOS.exe" if os.name == "nt" else "ContextOS"
    bundle_dir = DIST_DIR / "ContextOS"
    exe_path = bundle_dir / exe_name
    if not exe_path.is_file():
        raise SystemExit(f"Build finished but {exe_path} was not found.")

    print("\nBuild complete!")
    print(f"  Executable : {exe_path}")
    print(f"  Bundle size: {dir_size_mb(bundle_dir):.1f} MiB")
    print(f"  SHA-256    : {file_sha256(exe_path)}")
    print("\nLaunch your new desktop app by double-clicking ContextOS.exe!")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Build the standalone ContextOS desktop app.")
    parser.add_argument("--clean", action="store_true", help="Delete build/ and dist/ before building.")
    parser.add_argument("--icon-only", action="store_true", help="Only regenerate web/contextos.ico.")
    args = parser.parse_args()
    return build_app(clean=args.clean, icon_only=args.icon_only)


if __name__ == "__main__":
    raise SystemExit(main())
