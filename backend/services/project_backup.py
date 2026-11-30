"""Online backup and offline restore into a new BidPilot data directory."""

import argparse
from contextlib import closing
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
from typing import BinaryIO
from zipfile import ZIP_DEFLATED, ZipFile

from backend.config import OUTPUT_DIR

DB = "worksheets.sqlite3"
UPLOAD = re.compile(r"upload_(?:[0-9a-f]{8}|[0-9a-f]{32})\.(?:pdf|docx|md|txt)")


def backup(output: Path, archive: Path):
    database = output / DB
    if not database.is_file():
        raise ValueError("没有找到工作区数据库。")
    with tempfile.TemporaryDirectory(dir=archive.parent) as staging:
        snapshot = Path(staging) / DB
        with (
            closing(sqlite3.connect(database)) as live,
            closing(sqlite3.connect(snapshot)) as copy,
        ):
            live.backup(copy)
            ids = {r[0] for r in copy.execute("SELECT id FROM uploads")}
        with ZipFile(
            Path(staging) / "archive.zip",
            "w",
            compression=ZIP_DEFLATED,
            compresslevel=3,
        ) as z:
            z.write(snapshot, "outputs/" + DB)
            for key in sorted(ids):
                files = [
                    f
                    for f in (output.parent / "uploads").glob(key + ".*")
                    if UPLOAD.fullmatch(f.name)
                ]
                if len(files) != 1:
                    raise ValueError(f"上传原件缺失或存在歧义：{key}。备份未生成。")
                z.write(files[0], "uploads/" + files[0].name)
        result = Path(staging) / "archive.zip"
        result.chmod(0o600)
        os.link(
            result, archive
        )  # Publish a complete backup without overwriting a previous one.


def restore(archive: Path | BinaryIO, target: Path):
    if target.exists():
        raise ValueError("恢复目的地必须是尚不存在的新目录。")
    with tempfile.TemporaryDirectory(dir=target.parent) as staging:
        root = Path(staging) / "restored"
        (root / "outputs").mkdir(parents=True)
        (root / "uploads").mkdir()
        with ZipFile(archive) as z:
            for item in z.infolist():
                name = item.filename
                if name != "outputs/" + DB and not (
                    name.startswith("uploads/") and UPLOAD.fullmatch(name[8:])
                ):
                    raise ValueError("备份中包含无法识别的文件。")
                with z.open(item) as src, (root / name).open("xb") as dest:
                    (root / name).chmod(0o600)
                    shutil.copyfileobj(src, dest)
        if not (root / "outputs" / DB).is_file():
            raise ValueError("备份缺少工作区数据库。")
        with closing(sqlite3.connect(root / "outputs" / DB)) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("数据库完整性检查失败。")
            ids = {r[0] for r in db.execute("SELECT id FROM uploads")}
        if {f.stem for f in (root / "uploads").iterdir()} != ids:
            raise ValueError("原件清单与数据库不一致。")
        root.chmod(0o700)
        root.rename(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="备份及恢复单个工作区")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("backup").add_argument("archive", type=Path)
    restore_args = sub.add_parser("restore")
    restore_args.add_argument("archive", type=Path)
    restore_args.add_argument("target", type=Path)
    args = parser.parse_args()
    if args.command == "backup":
        backup(Path(OUTPUT_DIR), args.archive)
    elif str(args.archive) == "-":
        with tempfile.TemporaryFile(dir=args.target.parent) as stream:
            shutil.copyfileobj(sys.stdin.buffer, stream)
            stream.seek(0)
            restore(stream, args.target)
    else:
        restore(args.archive, args.target)
