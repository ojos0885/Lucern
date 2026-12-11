#!/usr/bin/env python
"""DeepTutor 完整备份 / 恢复 / 校验（T9 / K5）。

三个子命令：

    export   把「学习数据」打成一个 zip（默认写到 <home>/backups/）
    verify   只读校验：解压到临时目录，逐项核对数量与哈希，不改动任何现有数据
    restore  恢复到指定目录（默认先恢复到隔离目录做演练，--apply 才覆盖正式数据）

为什么不是「拷一份 data/」：

* `data/user/runtime/` 有 105 MB，是前端运行副本，可从安装包重建 —— 不备份。
* `data/parse_cache/` 23 MB，解析缓存，可重建 —— 不备份。
* `chat_history.db` 在服务运行时被占用，直接复制可能拿到半写状态 —— 用
  `sqlite3.Connection.backup()` 做一致性快照。
* 备份里的 `kb_config.json` 存的是绝对路径，换机器/换目录后必须改写，否则
  「恢复了但检索不到」——restore 会重写这些路径。

用法示例：

    python tools/dt-backup.py export
    python tools/dt-backup.py export --no-secrets        # 分享给他人用
    python tools/dt-backup.py verify backups/xxx.zip
    python tools/dt-backup.py restore backups/xxx.zip --into %TEMP%\\dt-restore
    python tools/dt-backup.py restore backups/xxx.zip --apply
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = 1
TOOL = "dt-backup"

# 直接整棵拷贝的目录（相对 data/）
INCLUDE_DIRS = [
    "user/settings",
    "user/workspace",
    "system/auth",
    "users",
    "knowledge_bases",
    "memory",
    "partners",
    "cron",
]
# 单独做一致性快照的数据库（相对 data/）
INCLUDE_DBS = ["user/chat_history.db", "user/usage.sqlite3", "system/web-source-sync.sqlite"]
# 明确不备份（可重建 / 体积大 / 属于运行时）
EXCLUDE = [
    {"path": "user/runtime", "reason": "前端运行副本，安装包可重建（105 MB）"},
    {"path": "parse_cache", "reason": "文档解析缓存，可重建（23 MB）"},
    {"path": "user/logs", "reason": "日志"},
    {"path": "electron-profile", "reason": "Edge/Electron 用户数据目录"},
]
# 含密钥或个人凭据的文件：--no-secrets 时替换为脱敏副本
SECRET_FILES = [
    "user/settings/model_catalog.json",
    "user/settings/auth.json",
    "system/auth/users.json",
]
# 恢复时需要重写绝对路径的文本文件（相对 data/）
PATH_REWRITE_SUFFIXES = {".json", ".yaml", ".yml", ".txt"}


# --------------------------------------------------------------------------- #
# 基础工具
# --------------------------------------------------------------------------- #
def home_root(arg: str | None) -> Path:
    if arg:
        return Path(arg).resolve()
    env = os.environ.get("DEEPTUTOR_HOME")
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parents[1]


def data_root(home: Path) -> Path:
    return home / "data"


def app_version(home: Path) -> str:
    try:
        import importlib.metadata as md

        return md.version("deeptutor")
    except Exception:
        return "unknown"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sqlite_counts(path: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    if not path.exists():
        return counts
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            names = [
                r[0]
                for r in con.execute(
                    "select name from sqlite_master where type='table' and name not like 'sqlite_%'"
                )
            ]
            for name in names:
                try:
                    counts[name] = con.execute(f'select count(*) from "{name}"').fetchone()[0]
                except sqlite3.Error:
                    continue
        finally:
            con.close()
    except sqlite3.Error:
        counts["__error__"] = -1
    return counts


def snapshot_sqlite(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    src_con = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    dst_con = sqlite3.connect(dst)
    try:
        src_con.backup(dst_con)
    finally:
        dst_con.close()
        src_con.close()


def redact(path: Path) -> str:
    """把密钥换成占位符，保留结构，便于他人在无密钥的情况下查看配置形状。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return "REDACTED (unreadable)"
    secrets_hit = 0

    def walk(node):
        nonlocal secrets_hit
        if isinstance(node, dict):
            for k, v in node.items():
                if isinstance(v, str) and k.lower() in {
                    "api_key",
                    "apikey",
                    "password_hash",
                    "api_secret",
                    "token",
                    "secret",
                    "access_token",
                    "refresh_token",
                } and v:
                    node[k] = "***REDACTED***"
                    secrets_hit += 1
                else:
                    walk(v)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(data)
    return json.dumps(data, ensure_ascii=False, indent=2) + f"\n/* {secrets_hit} secret(s) redacted */\n"


def kb_counts(root: Path) -> dict[str, int]:
    # root 是 data/，知识库配置在 data/knowledge_bases/kb_config.json
    cfg = root / "knowledge_bases" / "kb_config.json"
    if not cfg.exists():
        return {}
    try:
        data = json.loads(cfg.read_text(encoding="utf-8"))
    except Exception:
        return {}
    out: dict[str, int] = {}
    for name, meta in (data.get("knowledge_bases") or {}).items():
        versions = meta.get("index_versions") or []
        ready = [v for v in versions if v.get("ready", True)]
        out[name] = ready[-1].get("doc_count", 0) if ready else 0
    return out


def iter_files(base: Path, rel: str):
    target = base / rel
    if target.is_file():
        yield target
        return
    if not target.is_dir():
        return
    for p in sorted(target.rglob("*")):
        if p.is_file():
            yield p


# --------------------------------------------------------------------------- #
# export
# --------------------------------------------------------------------------- #
def learning_counts(root: Path) -> dict[str, int]:
    """把「学习数据」按用户能理解的种类清点一遍，写进 manifest 并用于恢复核对。

    这几类是本项目里真实存在的：
      对话 / 消息（chat_history.db）、练习与复习状态（practice_review_*）、
      笔记本条目（notebook_entries）、教材与阅读（user/workspace/reading 下的材料）、
      知识库（kb_config + version 目录）、设置（user/settings）。
    """
    counts: dict[str, int] = {}

    db = root / "user/chat_history.db"
    if db.exists():
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            try:
                for table, key in (
                    ("sessions", "sessions"),
                    ("messages", "messages"),
                    ("turns", "turns"),
                    ("notebook_entries", "notebook_entries"),
                    ("practice_review_state", "review_items"),
                    ("reading_quiz_pending", "reading_quiz_pending"),
                ):
                    try:
                        counts[key] = con.execute(f'select count(*) from "{table}"').fetchone()[0]
                    except sqlite3.Error:
                        counts[key] = 0
            finally:
                con.close()
        except sqlite3.Error:
            pass

    reading = root / "user/workspace/reading"
    if reading.exists():
        counts["reading_materials"] = sum(
            1 for p in reading.rglob("*") if p.is_file() and p.suffix.lower() in {".pdf", ".epub", ".md", ".txt"}
        )
    notes = root / "user/workspace/notebook"
    counts["notebook_files"] = sum(1 for p in notes.rglob("*.md")) if notes.exists() else 0

    kbs = kb_counts(root)
    counts["knowledge_bases"] = len(kbs)
    counts["settings_files"] = len(list((root / "user/settings").glob("*")))
    return counts


def cmd_export(args) -> int:
    home = home_root(args.home)
    root = data_root(home)
    if not root.exists():
        print(f"ERROR: data directory not found: {root}", file=sys.stderr)
        return 2

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = Path(args.out).resolve() if args.out else home / "backups"
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = "-noredact" if args.no_secrets else ""
    zip_path = out_dir / f"DeepTutor-backup-{stamp}{suffix}.zip"

    files: list[dict] = []
    db_counts: dict[str, dict[str, int]] = {}
    redacted: list[str] = []
    total_bytes = 0

    with tempfile.TemporaryDirectory(prefix="dt-backup-") as tmp:
        tmp_dir = Path(tmp)
        staged: list[tuple[Path, str]] = []  # (源文件, zip 内相对 data/ 的路径)

        for rel in INCLUDE_DIRS:
            for path in iter_files(root, rel):
                staged.append((path, path.relative_to(root).as_posix()))

        # 一致性快照
        for rel in INCLUDE_DBS:
            src = root / rel
            if not src.exists():
                continue
            snap = tmp_dir / Path(rel).name
            snapshot_sqlite(src, snap)
            staged.append((snap, rel))
            db_counts[rel] = sqlite_counts(snap)

        manifest_files = []
        for src, rel in staged:
            is_secret = rel in SECRET_FILES
            if args.no_secrets and is_secret:
                text = redact(src)
                payload = text.encode("utf-8")
                digest = hashlib.sha256(payload).hexdigest()
                redacted.append(rel)
            else:
                payload = None
                digest = sha256(src)
            size = len(payload) if payload is not None else src.stat().st_size
            total_bytes += size
            manifest_files.append(
                {
                    "path": f"data/{rel}",
                    "size": size,
                    "sha256": digest,
                    "secret": is_secret,
                    "redacted": rel in redacted,
                }
            )
            if payload is None:
                with zipfile.ZipFile(zip_path, "a", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                    z.write(src, f"data/{rel}")
            else:
                with zipfile.ZipFile(zip_path, "a", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                    z.writestr(f"data/{rel}", payload)

    manifest = {
        "schema": SCHEMA,
        "tool": TOOL,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "app": {
            "deeptutor": app_version(home),
            "python": sys.version.split()[0],
            "home": str(home),
            "data_root": str(root),
        },
        "options": {"no_secrets": bool(args.no_secrets)},
        "excluded": EXCLUDE,
        "counts": {
            "databases": db_counts,
            "knowledge_bases": kb_counts(root),
            "settings_files": len(list((root / "user/settings").glob("*"))),
        },
        "learning_counts": learning_counts(root),
        "secrets_included": [] if args.no_secrets else SECRET_FILES,
        "redacted": redacted,
        "files": manifest_files,
        "total_bytes": total_bytes,
    }

    with zipfile.ZipFile(zip_path, "a", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        z.writestr(
            "README.txt",
            "DeepTutor 学习数据备份\n"
            f"创建时间：{manifest['created_at']}\n"
            f"应用版本：{manifest['app']['deeptutor']}\n"
            f"文件数：{len(manifest_files)}\n\n"
            "包含：设置、对话与消息、练习与复习状态、笔记本、教材引用关系（知识库元数据与原文）、\n"
            "      账号（bcrypt 哈希）、伙伴/Memory 等学习数据。\n"
            "不含：前端运行副本 user/runtime、解析缓存 parse_cache、日志、模型权重、API 密钥另行说明。\n\n"
            "恢复：python tools/dt-backup.py restore <本文件> --into <目标目录>   # 先演练\n"
            "      python tools/dt-backup.py restore <本文件> --apply            # 覆盖正式数据（会先自动快照）\n",
        )

    size_mb = zip_path.stat().st_size / 1024 / 1024
    print(f"created {zip_path}")
    print(f"  files: {len(manifest_files)}  raw: {total_bytes/1024/1024:.1f} MB  zip: {size_mb:.1f} MB")
    print(f"  databases: {json.dumps(db_counts, ensure_ascii=False)}")
    if args.no_secrets:
        print(f"  secrets redacted: {len(redacted)} file(s)")
    return 0


# --------------------------------------------------------------------------- #
# verify / restore 共用
# --------------------------------------------------------------------------- #
def read_manifest(zip_path: Path) -> dict:
    with zipfile.ZipFile(zip_path) as z:
        return json.loads(z.read("manifest.json"))


def extract(zip_path: Path, target: Path, manifest: dict) -> None:
    """解压到 target/data/…，同时解析出 data 根。"""
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.filename in {"manifest.json", "README.txt"}:
                continue
            dest = target / info.filename
            dest.parent.mkdir(parents=True, exist_ok=True)
            with z.open(info) as src, dest.open("wb") as fh:
                shutil.copyfileobj(src, fh)


def rewrite_paths(restored_data: Path, old_data_root: str, new_data_root: str) -> list[str]:
    """把备份里的绝对路径改写成新位置，返回改动过的文件列表。"""
    changed: list[str] = []
    old_root = old_data_root.replace("\\", "/")
    old_home = str(Path(old_data_root).parent).replace("\\", "/")
    new_root = str(new_data_root).replace("\\", "/")
    new_home = str(new_data_root.parent).replace("\\", "/")

    for path in restored_data.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in PATH_REWRITE_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        original = text
        for sep_variants in (
            (old_data_root, str(new_data_root)),
            (old_root, new_root),
            (old_root.replace("/", "\\\\"), new_root.replace("/", "\\\\")),
            (old_home, new_home),
            (old_home.replace("/", "\\\\"), new_home.replace("/", "\\\\")),
        ):
            text = text.replace(sep_variants[0], sep_variants[1])
        if text != original:
            path.write_text(text, encoding="utf-8")
            changed.append(path.relative_to(restored_data).as_posix())
    return changed


def compare_counts(restored_data: Path, manifest: dict) -> list[str]:
    problems: list[str] = []
    for rel, expected in (manifest.get("counts", {}).get("databases") or {}).items():
        actual = sqlite_counts(restored_data / rel)
        for table, n in expected.items():
            if actual.get(table, 0) != n:
                problems.append(f"{rel}: table {table} expected {n}, got {actual.get(table, 0)}")
    for kb, expected_docs in (manifest.get("counts", {}).get("knowledge_bases") or {}).items():
        meta = restored_data / "knowledge_bases" / kb / "metadata.json"
        if not meta.exists():
            problems.append(f"knowledge base missing: {kb}")
            continue
        if expected_docs and not any((restored_data / "knowledge_bases" / kb).glob("version-*")):
            problems.append(f"knowledge base has no index version: {kb}")

    # 学习数据清点（对话、消息、笔记、复习项、教材、设置）逐项比对
    expected_learn = manifest.get("learning_counts") or {}
    if expected_learn:
        actual_learn = learning_counts(restored_data)
        for key, n in expected_learn.items():
            got = actual_learn.get(key, 0)
            if got != n:
                problems.append(f"learning_counts.{key}: expected {n}, got {got}")
    return problems


def cmd_verify(args) -> int:
    zip_path = Path(args.zip).resolve()
    if not zip_path.exists():
        print(f"ERROR: backup not found: {zip_path}", file=sys.stderr)
        return 2
    manifest = read_manifest(zip_path)

    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="dt-verify-") as tmp:
        tmp_dir = Path(tmp)
        extract(zip_path, tmp_dir, manifest)
        restored = tmp_dir / "data"

        # 1) 哈希
        checked = 0
        for entry in manifest.get("files", []):
            path = tmp_dir / entry["path"]
            if not path.exists():
                problems.append(f"missing: {entry['path']}")
                continue
            if sha256(path) != entry["sha256"]:
                problems.append(f"hash mismatch: {entry['path']}")
            checked += 1

        # 2) 结构 / 数量
        problems += compare_counts(restored, manifest)

        # 3) 路径改写演练（在临时目录里做，不影响任何正式数据）
        changed = rewrite_paths(restored, manifest["app"]["data_root"], restored)
        print(f"files checked: {checked}")
        print(f"paths rewritten (dry run): {len(changed)} file(s)")

    if problems:
        print("VERIFY FAILED:")
        for p in problems[:20]:
            print("  -", p)
        return 1
    print("VERIFY OK")
    print(f"  manifest: {manifest['tool']} schema {manifest['schema']}, created {manifest['created_at']}")
    print(f"  app: {manifest['app']['deeptutor']}")
    print(f"  secrets included: {len(manifest.get('secrets_included') or [])}")
    return 0


def clear_preserving(root: Path, preserve: set[str]) -> list[str]:
    """删除 root 下除 preserve 子树、以及根目录 *.log 之外的全部内容。

    逐层遍历而不是一次性 rmtree：`user/runtime` 必须保留，而 `user/` 下其它内容要删，
    所以当一个目录「部分是保留的」时只能下钻、不能整体删。
    返回被保留的相对路径（便于日志）。
    """
    kept: list[str] = []

    def walk(path: Path, rel: str) -> None:
        for child in sorted(path.iterdir()):
            child_rel = f"{rel}/{child.name}" if rel else child.name
            if any(child_rel == p or child_rel.startswith(p + "/") or p.startswith(child_rel + "/") for p in preserve):
                kept.append(child_rel)
                continue
            if child.is_dir():
                walk(child, child_rel)
                if not any(child.iterdir()):
                    child.rmdir()
            elif child.is_file() and child.suffix.lower() == ".log":
                kept.append(child_rel)
            else:
                child.unlink()

    walk(root, "")
    return kept


def services_running(root: Path) -> list[int]:
    """检查 splach/后端/前端/embedding 是否还占着端口 —— 恢复期间必须全部停掉。

    这里不引用 pick-ports.py（保持本工具可单文件分发），端口从 ports.env 读。
    """
    # 只有后端/前端持有 chat_history.db 与知识库；splash(8099)/embedding(8123) 只写日志，
    # 恢复期间保留它们的日志文件即可，不必强停。
    ports = {8001, 3782}
    env_file = root / "ports.env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if "=" in line:
                key, _, value = line.partition("=")
                if key.strip() in {"BACKEND_PORT", "FRONTEND_PORT"} and value.strip().isdigit():
                    ports.add(int(value.strip()))
    listening = []
    import socket

    for port in sorted(ports):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(0.25)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                listening.append(port)
    return listening


def cmd_restore(args) -> int:
    zip_path = Path(args.zip).resolve()
    if not zip_path.exists():
        print(f"ERROR: backup not found: {zip_path}", file=sys.stderr)
        return 2
    manifest = read_manifest(zip_path)
    home = home_root(args.home)
    live_data = data_root(home)

    if args.apply:
        busy = services_running(home)
        if busy:
            print(
                "ERROR: 服务仍在运行（端口 " + ", ".join(str(p) for p in busy) + "）。\n"
                "       恢复会替换 data/ 下的文件，必须先停服务：\n"
                "         cmd /c \"desktop\\stop-app.cmd\"    （或直接关掉 DeepTutor 窗口并结束 pythonw/node）\n"
                "       然后重新执行本条命令。",
                file=sys.stderr,
            )
            return 2
        if not args.force:
            confirm = input(
                f"将要覆盖 {live_data}\n"
                "现有数据会先打包到 backups/ 作为回滚点。输入 RESTORE 继续："
            ).strip()
            if confirm != "RESTORE":
                print("aborted")
                return 1
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        rollback = home / "backups" / f"pre-restore-{stamp}"
        rollback.parent.mkdir(parents=True, exist_ok=True)
        print(f"snapshot current data -> {rollback}")
        shutil.copytree(live_data, rollback, ignore=shutil.ignore_patterns("runtime", "parse_cache", "logs"))
        target = live_data
    else:
        target = Path(args.into).resolve() if args.into else Path(tempfile.mkdtemp(prefix="dt-restore-"))
        print(f"restoring into isolated dir: {target}")

    # 清空目标（保留运行时副本，否则前端会消失、需要重新从安装包复制 105 MB）
    PRESERVE = {"user/runtime", "parse_cache", "user/logs", "electron-profile"}
    if target.exists() and any(target.iterdir()):
        if args.apply:
            clear_preserving(target, PRESERVE)
        else:
            shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)

    extract(zip_path, target.parent if target.name == "data" else target, manifest)
    restored = target if target.name == "data" else target / "data"
    changed = rewrite_paths(restored, manifest["app"]["data_root"], restored)
    print(f"restored {len(manifest.get('files', []))} file(s); rewrote paths in {len(changed)} file(s)")

    problems = compare_counts(restored, manifest)
    if problems:
        print("RESTORE COMPLETED WITH PROBLEMS:")
        for p in problems[:20]:
            print("  -", p)
        return 1

    if args.apply:
        print(f"applied to {restored}")
        print("next: restart the app (desktop\\launch-desktop.vbs) and check 首页/知识库/复习 各一处")
    else:
        print(f"silent restore OK at {restored}")
        print("run `restore --apply` only after this drill looks right")
    return 0


# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser(description="DeepTutor learning-data backup / restore")
    ap.add_argument("--home", help="install root (default: DEEPTUTOR_HOME or parent of tools/)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("export", help="create a backup zip")
    e.add_argument("--out", help="output directory (default: <home>/backups)")
    e.add_argument("--no-secrets", action="store_true", help="redact API keys / password hashes")
    e.set_defaults(func=cmd_export)

    v = sub.add_parser("verify", help="verify a backup zip (read-only)")
    v.add_argument("zip")
    v.set_defaults(func=cmd_verify)

    r = sub.add_parser("restore", help="restore a backup zip")
    r.add_argument("zip")
    r.add_argument("--into", help="restore into this isolated directory (default: temp dir)")
    r.add_argument("--apply", action="store_true", help="overwrite live data (snapshots first)")
    r.add_argument("--force", action="store_true", help="skip the RESTORE confirmation")
    r.set_defaults(func=cmd_restore)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
