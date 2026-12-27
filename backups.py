"""Bounded folder backups, optional encryption and offline transfers."""
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from hashlib import sha256
from uuid import uuid4
from zipfile import ZipFile, ZIP_STORED, BadZipFile

DEPS = Path(__file__).resolve().parent / ".vault-deps"
if DEPS.is_dir():
    sys.path.insert(0, str(DEPS))
try:
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    from cryptography.fernet import Fernet, InvalidToken
    from base64 import urlsafe_b64encode
except ImportError:
    Fernet = None

MIB = 1024 ** 2
MAX_FILE = 64 * MIB
MAX_TREE = 256 * MIB
MAX_ITEMS = 3000
FOLDERS = {"editor", "explorer"}
SKIP = {".git", ".hg", ".svn", ".ssh", ".aws", ".gnupg", ".kube", ".docker", ".npmrc",
        ".pypirc", ".netrc", ".git-credentials", ".pgpass", "id_rsa", "id_ed25519", "id_ecdsa",
        ".venv", ".dev-db", ".vault-deps", ".capture", "__pycache__", "node_modules",
        "local-data", "credentials.json", "secrets", "secrets.json", ".ds_store", ".idea"}
SENSITIVE = {".key", ".pem", ".pfx", ".p12", ".pairing", ".dpapi", ".kdbx", ".ctxpack", ".pgpass"}


class VaultError(Exception):
    pass


def safe_relative(name):
    if not isinstance(name, str) or not name or len(name) > 1000:
        raise VaultError("Invalid archive path.")
    for part in name.split("/"):
        if (not part or part in (".", "..") or part.endswith((" ", "."))
                or re.search(r'[\\:*?"<>|\x00-\x1f]', part)
                or re.fullmatch(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", part, re.I)):
            raise VaultError("A name cannot be safely restored on both platforms.")
    return Path(*name.split("/"))


def stage_tree(root, folder, internal, stage_file):
    if root.is_symlink() or getattr(root, "is_junction", lambda: False)():
        raise VaultError("Choose the actual folder, not a link.")
    root = root.resolve(strict=True)
    if (not root.is_dir() or root.parent == root or root == Path.home().resolve()
            or root.is_relative_to(internal) or excluded(root)):
        raise VaultError("Choose a project folder outside ContextOS storage.")
    assets, files, dirs, names = {}, {}, [], set()
    total = skipped = 0
    todo = [root]
    while todo:
        directory = todo.pop()
        if directory.resolve(strict=True) != directory:
            raise VaultError("A directory changed during backup.")
        for p in sorted(directory.iterdir(), key=lambda item: item.name):
            if (excluded(p) or p.is_symlink() or getattr(p, "is_junction", lambda: False)()
                    or p.resolve(strict=True) == internal or getattr(p.lstat(), "st_file_attributes", 0) & 1024):
                skipped += 1
                continue
            rel = p.relative_to(root).as_posix()
            safe_relative(rel)
            if rel.casefold() in names or len(names) >= MAX_ITEMS:
                raise VaultError("Folder exceeds 3,000 entries or has conflicting names.")
            names.add(rel.casefold())
            if p.resolve(strict=True) != p:
                raise VaultError("A path changed during backup.")
            if p.is_dir():
                dirs.append(rel)
                todo.append(p)
            elif p.is_file() and p.stat().st_nlink == 1:
                total += p.stat().st_size
                if total > MAX_TREE:
                    raise VaultError("Project folder exceeds 256 MiB.")
                staged = stage_file(p, folder)
                files[rel] = staged[1]
                assets["part-" + staged[1]] = staged
            else:
                skipped += 1
    manifest = json.dumps(dict(files=files, dirs=dirs), sort_keys=True).encode()
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
        tmp.write(manifest)
    assets["copy"] = (Path(tmp.name), sha256(manifest).hexdigest(), len(manifest))
    return {"tree": assets, "skipped": skipped, "files": len(files), "bytes": total}


def excluded(path):
    name = path.name.casefold()
    return name in SKIP or name.startswith(".env") or path.suffix.lower() in SENSITIVE


def manifest_files(raw, assets):
    try:
        tree = json.loads(raw)
        files, dirs = tree["files"], tree["dirs"]
        if not isinstance(files, dict) or not isinstance(dirs, list) or len(files) + len(dirs) > MAX_ITEMS:
            raise ValueError
        seen = set()
        for name in [*dirs, *files]:
            safe_relative(name)
            if name.casefold() in seen:
                raise ValueError
            seen.add(name.casefold())
        for digest in files.values():
            if not re.fullmatch("[0-9a-f]{64}", digest) or assets.get("part-" + digest) != digest:
                raise ValueError
        return files, dirs
    except (ValueError, TypeError, KeyError, RecursionError) as exc:
        raise VaultError("Damaged folder manifest.") from exc


def recover_tree(vault, entry, folder):
    assets = entry["assets"]
    files, dirs = manifest_files(vault.read(assets["copy"]), assets)
    dest = folder / ("Project-" + uuid4().hex[:8])
    total = 0
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        staging = Path(tmp) / "tree"
        staging.mkdir()
        for name in dirs:
            (staging / safe_relative(name)).mkdir(parents=True, exist_ok=True)
        for name, digest in files.items():
            data = vault.read(digest)
            total += len(data)
            if total > MAX_TREE:
                raise VaultError("Project folder exceeds the recovery limit.")
            path = staging / safe_relative(name)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(data)
        staging.rename(dest)
    return dest


def cipher(password, salt):
    if Fernet is None:
        raise VaultError("Install the optional encryption library. See README.")
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise VaultError("Use a passphrase of 12 to 256 characters.")
    key = Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(password.encode("utf-8"))
    return Fernet(urlsafe_b64encode(key))


def decrypt(key, data):
    try:
        return key.decrypt(data)
    except InvalidToken:
        raise VaultError("Wrong passphrase or damaged encrypted data.") from None


def atomic_bytes(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        name = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            out.close()
            name.replace(path)
        finally:
            out.close()
            name.unlink(missing_ok=True)


class Protection:
    def __init__(self, root):
        self.marker = root / "protection-v1"
        self.key = None

    @property
    def locked(self):
        return self.marker.is_file() and self.key is None

    def status(self):
        return dict(installed=Fernet is not None, encrypted=self.marker.is_file(), locked=self.locked)

    def unlock(self, vault, password, enable=False):
        self.marker.parent.mkdir(exist_ok=True)
        if enable:
            if self.marker.exists():
                raise VaultError("Vault protection is already enabled.")
            # Fernet overhead counts against the on-disk quota. Check before changing anything.
            required = sum(4 * ((57 + (n // 16 + 1) * 16 + 2) // 3) for n in vault.sizes.values())
            if required > vault.limit:
                raise VaultError("Increase the vault limit before encrypting these copies.")
            for digest in vault.sizes:
                vault.read(digest)
            salt = os.urandom(16)
            key = cipher(password, salt)
            atomic_bytes(self.marker, b"P" + salt + key.encrypt(b"ContextOS vault 1"))
        if not self.marker.exists():
            raise VaultError("Vault protection is not enabled.")
        header = self.marker.read_bytes()
        key = cipher(password, header[1:17])
        if decrypt(key, header[17:]) != b"ContextOS vault 1" or header[:1] not in (b"P", b"E"):
            raise VaultError("Invalid vault header.")
        if header[:1] == b"P":
            # Restartable conversion. A failed write leaves the previous file in place.
            for digest in vault.sizes:
                path = vault.root / digest
                if path.is_symlink():
                    raise VaultError("Unexpected link in the vault.")
                data = path.read_bytes()
                if sha256(data).hexdigest() == digest:
                    atomic_bytes(path, key.encrypt(data))
                    vault.sizes[digest] = path.stat().st_size
                elif sha256(decrypt(key, data)).hexdigest() != digest:
                    raise VaultError("Damaged vault data.")
            atomic_bytes(self.marker, b"E" + header[1:])
        self.key = key


def export_pack(vault, saved, password):
    """Only archive-backed content and relative workspace links. No live app commands."""
    salt = os.urandom(16)
    key = cipher(password, salt)
    vault.exports.mkdir(parents=True, exist_ok=True)
    dest = vault.exports / (uuid4().hex + ".ctxpack")
    rows, written = [], {}
    total = 0
    with tempfile.TemporaryDirectory(dir=vault.exports) as temp:
        path = Path(temp) / dest.name
        with ZipFile(path, "x") as z:
            z.writestr("salt", salt)
            for item in saved["resources"]:
                entry = saved.get("vault", {}).get(item["id"], {})
                assets = entry.get("assets", {})
                if not assets.get("copy"):
                    continue
                kind = "pdf" if item["kind"] == "tab" else item["kind"]
                ext = ".pdf" if kind == "pdf" else Path(item["target"]).suffix.lower() if kind not in FOLDERS else ""
                row = dict(kind=kind, name=item["name"], priority=item["priority"], ext=ext, blobs={})
                if entry.get("tree"):
                    files, dirs = manifest_files(vault.read(assets["copy"]), assets)
                    row["linked"] = []
                    for other in saved["resources"]:
                        if (other["kind"] not in {"terminal", "editor-file"} or
                                saved["vault"].get(other["id"], {}).get("assets", {}).get("copy")):
                            continue
                        try:
                            rel = Path(other["target"]).relative_to(item["target"]).as_posix()
                        except ValueError:
                            continue
                        if (other["kind"] == "terminal" and (rel == "." or rel in dirs)
                                or other["kind"] == "editor-file" and rel in files):
                            row["linked"].append({"kind": other["kind"], "name": other["name"],
                                                  "path": rel, "priority": other["priority"],
                                                  "cursor": other.get("cursor")})
                if item.get("cursor"):
                    row["cursor"] = item["cursor"]
                for role, digest in assets.items():
                    if role != "copy" and not role.startswith("part-"):
                        continue
                    if digest not in written:
                        data = vault.read(digest)
                        total += len(data)
                        if total > MAX_TREE:
                            raise VaultError("Transfer exceeds 256 MiB of distinct files.")
                        written[digest] = str(len(written))
                        z.writestr(written[digest], key.encrypt(data))
                    row["blobs"][role] = [written[digest], digest]
                rows.append(row)
            if len(rows) > 22 or len(json.dumps(rows).encode()) > 2 * MIB:
                raise VaultError("Too much transfer metadata. Choose fewer resources.")
            if not rows:
                raise VaultError("Save at least one offline copy before exporting.")
            z.writestr("index", key.encrypt(json.dumps(rows).encode()))
        path.rename(dest)
    return {"path": str(dest), "count": len(rows)}


def checked_cursor(row):
    cursor = row.get("cursor")
    if cursor is None:
        return {}
    if (row["kind"] != "editor-file" or not isinstance(cursor, list) or len(cursor) != 2
            or any(type(v) is not int or not 1 <= v <= 10000000 for v in cursor)):
        raise ValueError
    return {"cursor": cursor}


def unpack(path, password, temp, allowed):
    """Read bounded encrypted members into generated names only, never extract archive paths."""
    if path.suffix.lower() != ".ctxpack" or not path.is_file() or path.stat().st_size > 360 * MIB:
        raise VaultError("Choose a ContextOS transfer file up to 360 MiB.")
    try:
        with ZipFile(path) as z:
            if (len(z.infolist()) > MAX_ITEMS + 30 or
                    any(i.compress_type != ZIP_STORED or i.file_size > 90 * MIB for i in z.infolist())
                    or z.getinfo("salt").file_size != 16 or z.getinfo("index").file_size > 4 * MIB):
                raise ValueError
            key = cipher(password, z.read("salt"))
            rows = json.loads(decrypt(key, z.read("index")))
            if not isinstance(rows, list) or not 1 <= len(rows) <= 22:
                raise ValueError
            total, result = 0, []
            for row in rows:
                kind, ext, name, priority = row["kind"], row["ext"], row["name"], row["priority"]
                if (kind not in FOLDERS | {"editor-file", "document", "pdf"} or
                        not isinstance(name, str) or not 1 <= len(name) <= 80 or
                        type(priority) is not int or not 0 <= priority <= 100 or
                        (kind in FOLDERS and ext != "") or (kind not in FOLDERS and ext not in allowed) or
                        (kind == "pdf" and ext != ".pdf") or (kind == "document" and ext not in {".doc", ".docx"})):
                    raise ValueError
                blobs = {}
                for role, (member, digest) in row["blobs"].items():
                    if not member.isdigit() or (role != "copy" and (kind not in FOLDERS or role != "part-" + digest)):
                        raise ValueError
                    data = decrypt(key, z.read(member))
                    total += len(data)
                    if len(data) > MAX_FILE or total > MAX_TREE + 4 * MIB or sha256(data).hexdigest() != digest:
                        raise ValueError
                    stage = temp / uuid4().hex
                    stage.write_bytes(data)
                    blobs[role] = (stage, digest, len(data))
                if "copy" not in blobs:
                    raise ValueError
                staged = blobs
                linked = []
                if kind in FOLDERS:
                    paths, dirs = manifest_files(blobs["copy"][0].read_bytes(), {k: v[1] for k, v in blobs.items()})
                    staged = dict(tree=blobs, skipped=0, files=len(paths),
                                  bytes=sum(blobs["part-" + digest][2] for digest in paths.values()))
                    for link in row.get("linked", []):
                        rel = link["path"]
                        if (len(linked) >= 1000 or not isinstance(link["name"], str)
                                or not 1 <= len(link["name"]) <= 80 or type(link["priority"]) is not int
                                or not 0 <= link["priority"] <= 100
                                or not (link["kind"] == "terminal" and (rel == "." or rel in dirs)
                                        or link["kind"] == "editor-file" and rel in paths)):
                            raise ValueError
                        linked.append((link["kind"], link["name"], rel, link["priority"], checked_cursor(link)))
                result.append((kind, name, priority, ext, staged, linked, checked_cursor(row)))
            return result
    except (BadZipFile, KeyError, AttributeError, TypeError, ValueError, RecursionError, RuntimeError, EOFError) as exc:
        raise VaultError("Invalid or damaged transfer file.") from exc
