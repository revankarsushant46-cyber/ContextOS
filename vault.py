"""Local, content-addressed storage. Snapshot manifests live in workspaces.json."""
from collections import Counter, OrderedDict
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import NamedTemporaryFile
from uuid import uuid4

MIB = 1024 * 1024
MAX_FILE = 64 * MIB
FILE_TYPES = {".pdf", ".doc", ".docx", ".md", ".txt", ".py", ".js", ".ts", ".html",
              ".css", ".java", ".c", ".cpp", ".h", ".csv", ".json", ".ipynb", ".xlsx"}
DIGEST = re.compile("[0-9a-f]{64}")


class VaultError(Exception):
    pass


def eligible(item):
    return (item["kind"] in {"pdf", "document", "editor-file"}
            and Path(item["target"]).suffix.lower() in FILE_TYPES)


def fingerprint(path, dest=None):
    digest = sha256()
    size = 0
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(MIB), b""):
            size += len(chunk)
            if size > MAX_FILE:
                raise VaultError("The file exceeds the 64 MiB limit.")
            digest.update(chunk)
            if dest is not None:
                dest.write(chunk)
    return digest.hexdigest(), size


def stage_file(source, folder):
    stat = source.stat()
    if not source.is_file() or stat.st_size > MAX_FILE:
        raise VaultError("Choose a regular file up to 64 MiB.")
    with NamedTemporaryFile(dir=folder, delete=False) as temp:
        digest, size = fingerprint(source, temp)
        temp.flush()
        os.fsync(temp.fileno())
    if size != stat.st_size or stat.st_mtime_ns != source.stat().st_mtime_ns:
        raise VaultError("File changed during capture. Save again.")
    return Path(temp.name), digest, size


def stage_page(url, folder, demo):
    worker = Path(__file__).with_name("capture_page.py")
    try:
        result = subprocess.run([sys.executable, "-B", str(worker), str(folder)],
                                input=(url + "\n" + demo).encode(), timeout=45,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise VaultError("Page capture timed out. Try a smaller page.") from None
    if result.returncode == 2:
        if sys.platform == "darwin":
            raise VaultError("Use the Mac ZIP with Chrome or Edge installed for web capture.")
        raise VaultError("Run Install Web Capture.cmd and check Chrome or Edge is installed.")
    if result.returncode:
        raise VaultError("Could not render this public page. Check connectivity and the URL.")
    assets = {}
    for label, filename in (("copy", "page.pdf"), ("text", "page.txt"), ("preview", "page.png")):
        path = folder / filename
        if path.is_file() and 0 < path.stat().st_size <= MAX_FILE:
            assets[label] = (path, *fingerprint(path))
    if "copy" not in assets:
        raise VaultError("No usable PDF was produced.")
    return assets


class Vault:
    def __init__(self, data_path, projects):
        self.root = data_path.parent / (data_path.stem + "-vault")
        self.exports = data_path.parent / "Recovered"
        self.settings = self.root / "limit-mib"
        self.limit = 1024 * MIB
        if self.settings.is_file():
            self.limit = int(self.settings.read_text()) * MIB
        self.sizes = {p.name: p.stat().st_size for p in self.root.glob("*")
                      if DIGEST.fullmatch(p.name) and p.is_file() and not p.is_symlink()}
        self.reindex(projects)

    def reindex(self, projects):
        self.refs = Counter()
        protected = set()
        for project in projects:
            for saved in project["snapshots"]:
                for entry in saved.get("vault", {}).values():
                    for role, digest in entry.get("assets", {}).items():
                        self.refs[digest] += 1
                        if role != "preview" or saved.get("pinned"):
                            protected.add(digest)
        # OrderedDict uses a doubly linked list. File timestamps preserve recency on restart.
        previews = (self.sizes.keys() & self.refs.keys()) - protected
        self.lru = OrderedDict.fromkeys(sorted(previews, key=lambda d: (self.root / d).stat().st_mtime_ns
                                               if (self.root / d).exists() else 0))

    def stats(self):
        return {"used": sum(self.sizes.values()), "limit": self.limit,
                "cache": sum(self.sizes[d] for d in self.lru),
                "saved": sum(max(0, self.refs[d] - 1) * n for d, n in self.sizes.items()),
                "unique": len(self.sizes)}

    def make_room(self, extra, limit):
        required = sum(self.sizes.values()) + extra - limit
        if required > sum(self.sizes[d] for d in self.lru):
            raise VaultError("Protected copies need more space. Increase the vault limit.")
        while required > 0:
            digest = next(iter(self.lru))
            (self.root / digest).unlink(missing_ok=True)
            self.lru.pop(digest)
            required -= self.sizes.pop(digest)

    def set_limit(self, mib):
        if type(mib) is not int or not 1 <= mib <= 102400:
            raise VaultError("Choose a limit from 1 to 102400 MiB.")
        self.root.mkdir(exist_ok=True)
        self.make_room(0, mib * MIB)
        temp = self.settings.with_suffix(".tmp")
        temp.write_text(str(mib))
        temp.replace(self.settings)
        self.limit = mib * MIB

    def put(self, staged):
        source, digest, size = staged
        self.root.mkdir(exist_ok=True)
        dest = self.root / digest
        if digest in self.sizes and dest.is_file() and not dest.is_symlink() and fingerprint(dest)[0] == digest:
            self.lru.pop(digest, None)
            return digest
        self.make_room(size - self.sizes.get(digest, 0), self.limit)
        source.replace(dest)
        self.sizes[digest] = size
        self.lru.pop(digest, None)
        return digest

    def install(self, staged):
        entries = {}
        # Primary copies get first claim on space, then text and finally screenshots.
        for role in ("copy", "text", "preview"):
            for rid, result in staged.items():
                entry = entries.setdefault(rid, {"assets": {}})
                if isinstance(result, str):
                    entry["error"] = result
                    continue
                if role not in result or "error" in entry:
                    continue
                try:
                    entry["assets"][role] = self.put(result[role])
                except (VaultError, OSError) as error:
                    entry["error" if role == "copy" else "warning"] = (
                        str(error) if isinstance(error, VaultError) else "Could not write to the vault.")
        return entries

    def verified(self, digest):
        if digest not in self.sizes:
            raise VaultError("The offline copy is unavailable.")
        path = self.root / digest
        if path.is_symlink() or not path.is_file() or fingerprint(path)[0] != digest:
            raise VaultError("The offline copy is missing or damaged.")
        if digest in self.lru:
            self.lru.move_to_end(digest)
            path.touch(exist_ok=True)
        return path

    def recover(self, item, entry, run_id, role="copy"):
        digest = entry.get("assets", {}).get(role)
        source = self.verified(digest)
        folder = self.exports / run_id
        folder.mkdir(parents=True, exist_ok=True)
        if item["kind"] == "tab":
            suffix = {"copy": ".pdf", "preview": ".png", "text": ".txt"}[role]
            name = re.sub(r"[^a-zA-Z0-9 _-]", "_", item["name"])[:55] + suffix
        else:
            if not eligible(item):
                raise VaultError("Unsupported file type.")
            filename = Path(item["target"])
            name = filename.stem[:55] + filename.suffix
        dest = folder / (uuid4().hex[:8] + "-" + name)
        with dest.open("xb") as out:
            try:
                if fingerprint(source, out)[0] != digest:
                    raise VaultError("Could not verify the recovered copy.")
            except Exception:
                out.close()
                dest.unlink(missing_ok=True)
                raise
        return dest
