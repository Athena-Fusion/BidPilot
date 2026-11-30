"""Persist private analysis requests and their exact completed result."""

import asyncio
import logging
from uuid import uuid4
from fastapi import HTTPException
from backend.services import project_store, workspace

log = logging.getLogger(__name__)


def enqueue(tender, actor, local_only=False):
    from backend.services.import_queue import wake

    workspace.signed_in(actor)
    workspace.authorize_upload(tender, actor)
    with project_store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        pending = db.execute(
            "SELECT id FROM analysis_jobs WHERE owner=? AND tender_id=? AND local_only=? AND state IN ('queued','running')",
            (actor, tender, local_only),
        ).fetchone()
        if pending:
            return pending[0]
        job = uuid4().hex
        db.execute(
            "INSERT INTO analysis_jobs(id,owner,tender_id,state,result_id,message,created,local_only) VALUES (?,?,?,'queued','','',?,?)",
            (job, actor, tender, workspace.now(), local_only),
        )
    wake.set()
    return job


def history(actor, job=None):
    workspace.signed_in(actor)
    with project_store.connection() as db:
        return [
            dict(r)
            for r in db.execute(
                """SELECT j.id,j.tender_id,j.state,j.result_id,j.message,j.created,
            n.filename FROM analysis_jobs j LEFT JOIN upload_names n ON n.id=j.tender_id
            WHERE j.owner=? AND (? IS NULL OR j.id=?) ORDER BY j.rowid DESC LIMIT 100""",
                (actor, job, job),
            )
        ]


def one():
    from backend.main import _analyze

    with project_store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        job = db.execute(
            "SELECT * FROM analysis_jobs WHERE state IN ('running','queued') ORDER BY rowid LIMIT 1"
        ).fetchone()
        if job is None:
            return False
        db.execute("UPDATE analysis_jobs SET state='running' WHERE id=?", (job["id"],))
    try:
        with project_store.connection() as db:
            if not db.execute(
                "SELECT 1 FROM accounts WHERE name=? AND digest IS NOT NULL",
                (job["owner"],),
            ).fetchone():
                raise HTTPException(403, "成员访问权限已撤销。")
        asyncio.run(
            _analyze(
                job["tender_id"],
                job["owner"],
                job["id"],
                local_only=bool(job["local_only"]),
            )
        )
    except Exception as exc:
        if not isinstance(exc, HTTPException):
            log.exception("分析任务未完成")
        message = (
            exc.detail
            if isinstance(exc, HTTPException)
            else "分析任务失败，请稍后重试。"
        )
        with project_store.connection() as db:
            db.execute(
                "UPDATE analysis_jobs SET state='failed',message=? WHERE id=?",
                (message, job["id"]),
            )
    return True
