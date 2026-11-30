"""Named workspace credentials and project access for one company installation."""

import argparse
from datetime import datetime, timezone
import hashlib
import secrets

from fastapi import Header, HTTPException

from backend.services.project_store import connection


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def provision(name: str, rotate: bool = False) -> str:
    name = name.strip()
    if not name or len(name) > 100 or not name.isprintable():
        raise ValueError("请输入有效的成员名称（最多 100 字）。")
    key = secrets.token_urlsafe(32)
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        exists = db.execute("SELECT 1 FROM accounts WHERE name=?", (name,)).fetchone()
        if bool(exists) != rotate:
            raise ValueError(
                "成员已存在，请使用 rotate。" if exists else "未找到该成员。"
            )
        db.execute(
            "INSERT INTO accounts VALUES (?,?) ON CONFLICT(name) DO UPDATE SET digest=excluded.digest",
            (name, hashlib.sha256(key.encode()).hexdigest()),
        )
    return key


def identity(authorization: str | None = Header(default=None)) -> str | None:
    if not authorization:
        return None
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or len(token) != 43:
        raise HTTPException(401, "成员密钥无效或已撤销，请重新登录。")
    with connection() as db:
        row = db.execute(
            "SELECT name FROM accounts WHERE digest=?",
            (hashlib.sha256(token.encode()).hexdigest(),),
        ).fetchone()
    if not row:
        raise HTTPException(401, "成员密钥无效或已撤销，请重新登录。")
    return row[0]


def signed_in(actor):
    if actor is None:
        raise HTTPException(401, "请使用工作区成员密钥登录。")
    return actor


def project_role(db, sheet_id, actor):
    row = db.execute(
        "SELECT role FROM members WHERE sheet_id=? AND name=?", (sheet_id, actor)
    ).fetchone()
    if row:
        return row[0]
    if not db.execute("SELECT 1 FROM worksheets WHERE id=?", (sheet_id,)).fetchone():
        raise HTTPException(404, "未找到该项目。")
    signed_in(actor)
    raise HTTPException(403, "当前成员没有该项目的访问权限。")


def require_role(db, sheet_id, actor, roles):
    role = project_role(db, sheet_id, actor)
    if role not in roles:
        raise HTTPException(403, "当前成员没有执行此操作的权限。")
    return role


def authorize_upload(tender_id, actor):
    if not tender_id.startswith("upload_"):
        return
    signed_in(actor)
    with connection() as db:
        if not db.execute(
            "SELECT 1 FROM uploads WHERE id=? AND owner=?", (tender_id, actor)
        ).fetchone():
            raise HTTPException(404, "未找到该成员的上传文件。")


def log_event(db, sheet_id, actor, action, block_id=None, detail=""):
    db.execute(
        "INSERT INTO audit(sheet_id,actor,action,block_id,detail,created) VALUES(?,?,?,?,?,?)",
        (sheet_id, actor, action, block_id, detail, now()),
    )


def main():
    parser = argparse.ArgumentParser(description="BidPilot 工作区成员管理")
    parser.add_argument(
        "action", choices=["add", "rotate", "revoke", "claim-project", "claim-upload"]
    )
    parser.add_argument("name")
    parser.add_argument("--id", help="旧项目或旧上传文件 ID")
    args = parser.parse_args()
    if args.action in {"add", "rotate"}:
        try:
            print(provision(args.name, args.action == "rotate"))
        except ValueError as exc:
            parser.error(str(exc))
        return
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute(
            "SELECT 1 FROM accounts WHERE name=?", (args.name,)
        ).fetchone():
            parser.error("未找到该成员。")
        if args.action == "revoke":
            db.execute("UPDATE accounts SET digest=NULL WHERE name=?", (args.name,))
        elif args.action == "claim-upload":
            from backend.main import _uploaded_file_path

            if not args.id:
                parser.error("请提供旧上传文件的 --id。")
            _uploaded_file_path(args.id)
            if db.execute("SELECT 1 FROM uploads WHERE id=?", (args.id,)).fetchone():
                parser.error("该上传文件已有所有者。")
            db.execute("INSERT INTO uploads VALUES (?,?)", (args.id, args.name))
        else:
            if not db.execute(
                "SELECT 1 FROM worksheets WHERE id=?", (args.id,)
            ).fetchone():
                parser.error("请提供有效的旧项目 --id。")
            if db.execute(
                "SELECT 1 FROM members WHERE sheet_id=?", (args.id,)
            ).fetchone():
                parser.error("该项目已有所有者。")
            db.execute(
                "INSERT INTO members VALUES (?,?, 'owner')", (args.id, args.name)
            )
            log_event(db, args.id, args.name, "管理员移交旧项目")


if __name__ == "__main__":
    main()
