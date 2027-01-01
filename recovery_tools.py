"""Offline recovery upgrades: folder watch fingerprints, FTS5 search, vault health, and SSD backup."""

from datetime import datetime, timezone
import difflib
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile

from backups import MAX_ITEMS, VaultError, excluded, manifest_files, safe_relative

TEXT_SUFFIXES = {
    ".md", ".txt", ".py", ".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs",
    ".html", ".css", ".json", ".csv", ".yaml", ".yml", ".toml", ".xml",
    ".java", ".c", ".cpp", ".h", ".hpp", ".rs", ".go", ".sql", ".sh", ".ps1",
    ".ipynb", ".log", ".ini", ".cfg",
}
MAX_INDEX_BYTES = 1024 * 1024
DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
SSD_FORMAT = "contextos-ssd-backup"
SSD_VERSION = 1
WORD_RE = re.compile(r"[A-Za-z0-9_]+")


def folder_fingerprint(target, internal_root):
    """Return a fast metadata-only SHA-256 fingerprint for a watched project folder.

    Never reads file contents during background polling; respects vault exclusions
    and skips symlinks/junctions.
    """
    try:
        root = Path(target)
        if root.is_symlink() or getattr(root, "is_junction", lambda: False)():
            return [str(target), None]
        root = root.resolve(strict=True)
        if (
            not root.is_dir()
            or root.parent == root
            or root == Path.home().resolve()
            or root.is_relative_to(internal_root)
            or excluded(root)
        ):
            return [str(target), None]
    except (OSError, ValueError):
        return [str(target), None]

    digest = sha256()
    seen = 0
    todo = [root]
    while todo:
        directory = todo.pop()
        try:
            entries = sorted(directory.iterdir(), key=lambda item: item.name)
        except OSError:
            continue
        for path in entries:
            if (
                excluded(path)
                or path.is_symlink()
                or getattr(path, "is_junction", lambda: False)()
            ):
                continue
            try:
                resolved = path.resolve(strict=True)
                if resolved == internal_root:
                    continue
                if getattr(path.lstat(), "st_file_attributes", 0) & 1024:
                    continue
                rel = path.relative_to(root).as_posix()
                seen += 1
                if seen > MAX_ITEMS:
                    digest.update(b":TRUNCATED:")
                    return [str(target), digest.hexdigest(), seen]
                if path.is_dir():
                    digest.update(f"D:{rel}\n".encode("utf-8", errors="ignore"))
                    todo.append(path)
                elif path.is_file():
                    stat = path.stat()
                    digest.update(f"F:{rel}:{stat.st_size}:{stat.st_mtime_ns}\n".encode("utf-8", errors="ignore"))
            except (OSError, ValueError):
                continue
    return [str(target), digest.hexdigest(), seen]


def _fts_query(raw):
    """Turn arbitrary user input into a safe FTS5 prefix-AND query."""
    tokens = WORD_RE.findall(raw or "")
    if not tokens:
        return ""
    return " AND ".join(f'"{tok}"*' for tok in tokens[:12])


def _decode_searchable(data):
    if len(data) > MAX_INDEX_BYTES or b"\x00" in data[:4096]:
        return None
    return data.decode("utf-8", errors="ignore")


class OfflineSearchIndex:
    """In-memory SQLite FTS5 index across archived files, project folders, and webpage text.

    Kept strictly in RAM so decrypted vault contents never hit disk as plaintext.
    """

    def __init__(self):
        self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        self.conn.execute(
            "CREATE VIRTUAL TABLE docs USING fts5("
            "workspace_id UNINDEXED, workspace_name, snapshot_at UNINDEXED, snapshot_name, "
            "resource_id UNINDEXED, resource_name, kind UNINDEXED, member, content, "
            "tokenize='porter unicode61')"
        )
        self._indexed_keys = set()

    def _index_blob(self, meta, digest, vault):
        key = (meta["workspace_id"], meta["snapshot_at"], meta["resource_id"], meta["member"], digest)
        if key in self._indexed_keys:
            return
        try:
            raw = vault.read(digest)
        except VaultError:
            return
        text = _decode_searchable(raw)
        if text is None:
            return
        self.conn.execute(
            "INSERT INTO docs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                meta["workspace_id"],
                meta["workspace_name"],
                meta["snapshot_at"],
                meta["snapshot_name"],
                meta["resource_id"],
                meta["resource_name"],
                meta["kind"],
                meta["member"],
                text,
            ),
        )
        self._indexed_keys.add(key)

    def sync(self, projects, vault, workspace_id=None):
        """Incrementally add any newly archived text/code/webpage blobs."""
        if vault.protection.locked:
            raise VaultError("Unlock the vault before searching archived content.")
        for project in projects:
            if workspace_id and project["id"] != workspace_id:
                continue
            for saved in project["snapshots"]:
                vault_entries = saved.get("vault", {})
                by_id = {r["id"]: r for r in saved["resources"]}
                for rid, entry in vault_entries.items():
                    item = by_id.get(rid)
                    if not item:
                        continue
                    assets = entry.get("assets", {})
                    base_meta = {
                        "workspace_id": project["id"],
                        "workspace_name": project["name"],
                        "snapshot_at": saved["at"],
                        "snapshot_name": saved["name"],
                        "resource_id": rid,
                        "resource_name": item["name"],
                        "kind": item["kind"],
                    }
                    if item["kind"] == "tab" and assets.get("text"):
                        self._index_blob(base_meta | {"member": "page.txt"}, assets["text"], vault)
                    elif entry.get("tree") and assets.get("copy"):
                        try:
                            files, _ = manifest_files(vault.read(assets["copy"]), assets)
                        except VaultError:
                            continue
                        for rel, digest in files.items():
                            if Path(rel).suffix.lower() in TEXT_SUFFIXES:
                                self._index_blob(base_meta | {"member": rel}, digest, vault)
                    elif assets.get("copy") and Path(item["target"]).suffix.lower() in TEXT_SUFFIXES:
                        self._index_blob(base_meta | {"member": Path(item["target"]).name}, assets["copy"], vault)
        self.conn.commit()

    def search(self, query, workspace_id=None, limit=25):
        fts = _fts_query(query)
        if not fts:
            return []
        limit = max(1, min(int(limit), 100))
        sql = (
            "SELECT workspace_id, workspace_name, snapshot_at, snapshot_name, "
            "resource_id, resource_name, kind, member, "
            "snippet(docs, 8, '[', ']', '…', 18), bm25(docs) "
            "FROM docs WHERE docs MATCH ?"
        )
        params = [fts]
        if workspace_id:
            sql += " AND workspace_id = ?"
            params.append(workspace_id)
        sql += " ORDER BY bm25(docs) LIMIT ?"
        params.append(limit)
        rows = self.conn.execute(sql, params).fetchall()
        return [
            {
                "workspace_id": row[0],
                "workspace_name": row[1],
                "at": row[2],
                "snapshot_name": row[3],
                "resource_id": row[4],
                "resource_name": row[5],
                "kind": row[6],
                "member": row[7],
                "snippet": row[8],
                "score": round(-float(row[9]), 3),
            }
            for row in rows
        ]

    def count(self):
        return self.conn.execute("SELECT COUNT(*) FROM docs").fetchone()[0]

    def clear(self):
        self.conn.execute("DELETE FROM docs")
        self.conn.commit()
        self._indexed_keys.clear()


def vault_health(vault, projects, verify_hashes=False):
    """Compute global vault usage, deduplication savings, orphans, and integrity status."""
    stats = vault.stats()
    referenced = set(vault.refs.keys())
    on_disk = set(vault.sizes.keys())
    orphans = sorted(on_disk - referenced)
    missing = sorted(referenced - on_disk)
    orphan_bytes = sum(vault.sizes.get(d, 0) for d in orphans)
    total_logical = stats["used"] + stats["saved"]
    dedup_ratio = round((stats["saved"] / total_logical) * 100, 1) if total_logical > 0 else 0.0
    utilization = round((stats["used"] / stats["limit"]) * 100, 1) if stats["limit"] > 0 else 0.0

    workspaces = []
    for project in projects:
        ws_digests = set()
        copy_count = 0
        for saved in project["snapshots"]:
            for entry in saved.get("vault", {}).values():
                assets = entry.get("assets", {})
                if "copy" in assets:
                    copy_count += 1
                ws_digests.update(assets.values())
        ws_bytes = sum(vault.sizes.get(d, 0) for d in ws_digests)
        workspaces.append({
            "id": project["id"],
            "name": project["name"],
            "snapshots": len(project["snapshots"]),
            "offline_copies": copy_count,
            "unique_bytes": ws_bytes,
        })

    integrity = {"checked": False, "verified": 0, "corrupt": [], "locked": vault.protection.locked}
    if verify_hashes and not vault.protection.locked:
        integrity["checked"] = True
        for digest in sorted(on_disk):
            try:
                vault.read(digest)
                integrity["verified"] += 1
            except VaultError:
                integrity["corrupt"].append(digest)

    healthy = not missing and not integrity["corrupt"]
    return {
        "healthy": healthy,
        "stats": stats,
        "utilization_percent": utilization,
        "dedup_ratio_percent": dedup_ratio,
        "total_references": sum(vault.refs.values()),
        "orphans": {"count": len(orphans), "bytes": orphan_bytes},
        "missing": {"count": len(missing), "digests": missing[:20]},
        "integrity": integrity,
        "workspaces": workspaces,
        "encrypted": vault.protection.status()["encrypted"],
        "locked": vault.protection.locked,
    }


def prune_orphan_blobs(vault, projects):
    """Remove only SHA-256 blobs on disk with zero snapshot references."""
    vault.reindex(projects)
    referenced = set(vault.refs.keys())
    orphans = [digest for digest in list(vault.sizes.keys()) if digest not in referenced]
    reclaimed = 0
    for digest in orphans:
        path = vault.root / digest
        if path.is_file() and not path.is_symlink():
            reclaimed += vault.sizes.pop(digest, 0)
            path.unlink(missing_ok=True)
            vault.lru.pop(digest, None)
    return {"removed": len(orphans), "reclaimed_bytes": reclaimed}


def _hash_copy(source, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    digest = sha256()
    size = 0
    with source.open("rb") as src, dest.open("wb") as out:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(chunk)
            out.write(chunk)
            size += len(chunk)
        out.flush()
        os.fsync(out.fileno())
    return digest.hexdigest(), size


def ssd_backup(data_path, vault, destination):
    """Create a checksum-verified offline disaster-recovery backup on an external drive/folder.

    Includes workspaces.json, optional session metadata, and the vault (including
    protection-v1 marker if encrypted). Excludes .dpapi API keys and .pairing tokens.
    """
    dest_root = Path(destination).resolve()
    internal = data_path.parent.resolve()
    if not dest_root.is_dir():
        raise VaultError("Choose an existing destination folder or mounted SSD.")
    if dest_root == internal or dest_root.is_relative_to(internal):
        raise VaultError("Choose a destination outside ContextOS local storage.")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    backup_name = f"ContextOS-Backup-{stamp}"
    final_dir = dest_root / backup_name
    counter = 2
    while final_dir.exists():
        final_dir = dest_root / f"{backup_name}-{counter}"
        counter += 1

    staging_parent = tempfile.mkdtemp(dir=dest_root, prefix=".contextos-backup-")
    staging = Path(staging_parent) / "payload"
    staging.mkdir()
    files = {}
    total_bytes = 0
    try:
        candidates = [(data_path, data_path.name)]
        session_file = data_path.with_suffix(".session.json")
        if session_file.is_file():
            candidates.append((session_file, session_file.name))
        if vault.root.is_dir():
            vault_dir_name = vault.root.name
            for item in sorted(vault.root.iterdir(), key=lambda p: p.name):
                if item.is_symlink() or not item.is_file():
                    continue
                if DIGEST_RE.fullmatch(item.name) or item.name in {"protection-v1", "limit-mib"}:
                    candidates.append((item, f"{vault_dir_name}/{item.name}"))

        for src, rel in candidates:
            if not src.is_file():
                continue
            digest, size = _hash_copy(src, staging / Path(*rel.split("/")))
            files[rel] = {"sha256": digest, "size": size}
            total_bytes += size

        manifest = {
            "format": SSD_FORMAT,
            "version": SSD_VERSION,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "file_count": len(files),
            "total_bytes": total_bytes,
            "encrypted": vault.protection.status()["encrypted"],
            "excluded": ["NVIDIA DPAPI credential", "Extension pairing key"],
            "files": files,
        }
        manifest_path = staging / "MANIFEST.json"
        manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
        staging.rename(final_dir)
    except Exception:
        shutil.rmtree(staging_parent, ignore_errors=True)
        raise
    else:
        shutil.rmtree(staging_parent, ignore_errors=True)

    return {
        "path": str(final_dir),
        "file_count": len(files),
        "total_bytes": total_bytes,
        "encrypted": manifest["encrypted"],
        "created_at": manifest["created_at"],
    }


def ssd_verify(backup_dir, data_name="workspaces.json"):
    """Verify every file listed in an SSD backup MANIFEST.json by size and SHA-256."""
    root = Path(backup_dir).resolve()
    manifest_path = root / "MANIFEST.json"
    if not root.is_dir() or not manifest_path.is_file():
        raise VaultError("Select a ContextOS backup folder containing MANIFEST.json.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("format") != SSD_FORMAT or manifest.get("version") != SSD_VERSION:
            raise ValueError("Unsupported backup manifest format.")
        files = manifest["files"]
        if not isinstance(files, dict):
            raise ValueError("Invalid manifest file map.")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise VaultError("Invalid or damaged backup MANIFEST.json.") from exc

    verified = 0
    missing = []
    corrupt = []
    total_bytes = 0
    for rel, meta in files.items():
        safe = safe_relative(rel)
        target = root / safe
        if not target.is_file() or target.is_symlink():
            missing.append(rel)
            continue
        expected_hash = meta.get("sha256", "")
        expected_size = meta.get("size", -1)
        digest = sha256()
        size = 0
        with target.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
                size += len(chunk)
        if size != expected_size or digest.hexdigest() != expected_hash:
            corrupt.append(rel)
        else:
            verified += 1
            total_bytes += size

    workspace_count = None
    snapshot_count = None
    if data_name in files and data_name not in missing and data_name not in corrupt:
        try:
            parsed = json.loads((root / safe_relative(data_name)).read_text(encoding="utf-8"))
            if isinstance(parsed, list) and all(
                isinstance(ws, dict) and "id" in ws and "name" in ws and isinstance(ws.get("snapshots"), list)
                for ws in parsed
            ):
                workspace_count = len(parsed)
                snapshot_count = sum(len(ws["snapshots"]) for ws in parsed)
        except (OSError, ValueError, TypeError):
            pass

    return {
        "valid": not missing and not corrupt,
        "path": str(root),
        "created_at": manifest.get("created_at"),
        "encrypted": bool(manifest.get("encrypted")),
        "verified_files": verified,
        "total_files": len(files),
        "total_bytes": total_bytes,
        "workspace_count": workspace_count,
        "snapshot_count": snapshot_count,
        "missing_files": missing,
        "corrupt_files": corrupt,
    }


def _restore_allowlisted(rel, data_name, session_name, vault_dir_name):
    parts = safe_relative(rel).parts
    if len(parts) == 1 and parts[0] in {data_name, session_name}:
        return True
    if len(parts) == 2 and parts[0] == vault_dir_name:
        return bool(DIGEST_RE.fullmatch(parts[1]) or parts[1] in {"protection-v1", "limit-mib"})
    return False


def _replace_with_rollback(target, source, backup_slot, moved):
    if target.exists() or target.is_symlink():
        target.rename(backup_slot)
        moved.append((target, backup_slot))
    else:
        moved.append((target, None))
    if source is not None and source.exists():
        source.rename(target)


def ssd_restore(backup_dir, data_path, vault):
    """Verify and atomically restore workspaces, optional session state, and vault from an SSD backup.

    Refuses damaged backups, skips unknown entries, leaves .dpapi and .pairing untouched,
    and rolls back automatically if swapping files fails.
    """
    root = Path(backup_dir).resolve()
    internal = data_path.parent.resolve()
    if root == internal or root.is_relative_to(internal):
        raise VaultError("Choose an external backup folder outside ContextOS local storage.")

    check = ssd_verify(root, data_path.name)
    if not check["valid"]:
        raise VaultError("Backup failed SHA-256 verification. Refusing to restore damaged files.")

    manifest = json.loads((root / "MANIFEST.json").read_text(encoding="utf-8"))
    files = manifest["files"]
    data_name = data_path.name
    session_file = data_path.with_suffix(".session.json")
    session_name = session_file.name
    vault_dir_name = vault.root.name

    if data_name not in files or check["workspace_count"] is None:
        raise VaultError("Backup does not contain a valid ContextOS workspaces file.")

    for rel in files:
        if not _restore_allowlisted(rel, data_name, session_name, vault_dir_name):
            raise VaultError(f"Backup manifest contains unexpected entry: {rel}")

    internal.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(dir=internal, prefix=".contextos-restore-"))
    staged = work_dir / "staged"
    rollback = work_dir / "rollback"
    staged_vault = staged / vault_dir_name
    staged.mkdir()
    rollback.mkdir()
    staged_vault.mkdir()
    total_bytes = 0
    restored_files = 0
    moved = []

    try:
        for rel, meta in files.items():
            safe = safe_relative(rel)
            src = root / safe
            if not src.is_file() or src.is_symlink():
                raise VaultError(f"Backup file missing or unsafe: {rel}")
            digest, size = _hash_copy(src, staged / safe)
            if size != meta.get("size", -1) or digest != meta.get("sha256", ""):
                raise VaultError(f"Backup file changed during restore: {rel}")
            total_bytes += size
            restored_files += 1

        staged_data = staged / data_name
        parsed_projects = json.loads(staged_data.read_text(encoding="utf-8"))
        if not isinstance(parsed_projects, list) or not all(
            isinstance(ws, dict) and "id" in ws and "name" in ws and isinstance(ws.get("snapshots"), list)
            for ws in parsed_projects
        ):
            raise VaultError("Restored workspaces file is invalid.")

        staged_session = staged / session_name
        if staged_session.is_file():
            parsed_session = json.loads(staged_session.read_text(encoding="utf-8"))
            if not isinstance(parsed_session, dict):
                raise VaultError("Restored session metadata is invalid.")

        try:
            _replace_with_rollback(data_path, staged_data, rollback / data_name, moved)
            _replace_with_rollback(
                session_file,
                staged_session if staged_session.is_file() else None,
                rollback / session_name,
                moved,
            )
            _replace_with_rollback(vault.root, staged_vault, rollback / vault_dir_name, moved)
        except Exception:
            for target, prev in reversed(moved):
                if target.exists():
                    if target.is_dir():
                        shutil.rmtree(target, ignore_errors=True)
                    else:
                        target.unlink(missing_ok=True)
                if prev is not None and prev.exists():
                    prev.rename(target)
            raise
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    return {
        "restored": True,
        "path": str(root),
        "created_at": check["created_at"],
        "file_count": restored_files,
        "total_bytes": total_bytes,
        "workspace_count": len(parsed_projects),
        "snapshot_count": sum(len(ws["snapshots"]) for ws in parsed_projects),
        "encrypted": check["encrypted"],
    }


def file_version_diff(vault, older_entry, newer_entry, member="", from_label="", to_label=""):
    """Compare two archived vault entries (single file, folder member, or entire folder tree)."""
    if vault.protection.locked:
        raise VaultError("Unlock the vault before comparing archived versions.")
    older_assets = (older_entry or {}).get("assets", {})
    newer_assets = (newer_entry or {}).get("assets", {})
    if "copy" not in older_assets or "copy" not in newer_assets:
        raise VaultError("Both snapshots must contain an archived copy to compare.")

    is_tree = bool(older_entry.get("tree") or newer_entry.get("tree"))
    if is_tree and not member:
        old_files, _ = manifest_files(vault.read(older_assets["copy"]), older_assets)
        new_files, _ = manifest_files(vault.read(newer_assets["copy"]), newer_assets)
        added = sorted(rel for rel in new_files if rel not in old_files)
        removed = sorted(rel for rel in old_files if rel not in new_files)
        changed = sorted(rel for rel in new_files if rel in old_files and new_files[rel] != old_files[rel])
        unchanged = sum(1 for rel in new_files if rel in old_files and new_files[rel] == old_files[rel])
        return {
            "kind": "tree",
            "same": not added and not removed and not changed,
            "from_at": from_label,
            "to_at": to_label,
            "added_files": added[:100],
            "removed_files": removed[:100],
            "changed_files": changed[:100],
            "unchanged_count": unchanged,
        }

    if member:
        old_files, _ = manifest_files(vault.read(older_assets["copy"]), older_assets)
        new_files, _ = manifest_files(vault.read(newer_assets["copy"]), newer_assets)
        if member not in old_files or member not in new_files:
            raise VaultError("This file is missing from one of the selected versions.")
        old_digest, new_digest = old_files[member], new_files[member]
    else:
        old_digest, new_digest = older_assets["copy"], newer_assets["copy"]

    old_raw = vault.read(old_digest)
    new_raw = vault.read(new_digest)
    if old_digest == new_digest:
        return {
            "kind": "text" if _decode_searchable(new_raw) is not None else "binary",
            "same": True,
            "member": member,
            "from_at": from_label,
            "to_at": to_label,
            "added": 0,
            "removed": 0,
            "lines": [],
            "truncated": False,
        }

    old_text = _decode_searchable(old_raw)
    new_text = _decode_searchable(new_raw)
    if old_text is None or new_text is None:
        return {
            "kind": "binary",
            "same": False,
            "member": member,
            "from_at": from_label,
            "to_at": to_label,
            "older_size": len(old_raw),
            "newer_size": len(new_raw),
        }

    diff_lines = list(difflib.unified_diff(
        old_text.splitlines(),
        new_text.splitlines(),
        fromfile=from_label or "older",
        tofile=to_label or "newer",
        lineterm="",
        n=2,
    ))
    added_count = sum(1 for line in diff_lines if line.startswith("+") and not line.startswith("+++"))
    removed_count = sum(1 for line in diff_lines if line.startswith("-") and not line.startswith("---"))
    max_lines = 300
    return {
        "kind": "text",
        "same": False,
        "member": member,
        "from_at": from_label,
        "to_at": to_label,
        "added": added_count,
        "removed": removed_count,
        "lines": diff_lines[:max_lines],
        "truncated": len(diff_lines) > max_lines,
    }
