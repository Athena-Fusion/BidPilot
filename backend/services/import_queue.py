"""Durable document imports, serialized per installation and resumable after a restart."""

from contextlib import asynccontextmanager
import hashlib
import logging
from threading import Event, Thread
from uuid import uuid4

from fastapi import HTTPException
from filelock import FileLock, Timeout

from backend.services import project_store, worksheet_service as sheets, workspace
from backend.services.document_loader import DocumentReadError

log = logging.getLogger(__name__)
wake = Event()


def enqueue(key, actor, kind, base, contents):
    digest = hashlib.sha256()
    for name, raw in contents:
        digest.update(name.encode() + b"\x00" + hashlib.sha256(raw).digest())
    signature = digest.hexdigest()
    with project_store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        workspace.require_role(db, key, actor, {"owner", "editor"})
        active = db.execute(
            "SELECT id,digest FROM imports WHERE sheet_id=? AND kind=? AND state IN ('queued','running')",
            (key, kind),
        ).fetchone()
        if active:
            if active["digest"] == signature:
                return active["id"]
            raise HTTPException(409, "本项目已有同类文件正在导入，请等待其完成。")
        job = uuid4().hex
        db.execute(
            """INSERT INTO imports(id,sheet_id,actor,kind,base_revision,digest,state,total,progress,message,created)
                      VALUES(?,?,?,?,?,?,'queued',?,0,'',?)""",
            (job, key, actor, kind, base, signature, len(contents), workspace.now()),
        )
        db.executemany(
            "INSERT INTO import_files VALUES (?,?,?,?)",
            [(job, i, name, raw) for i, (name, raw) in enumerate(contents)],
        )
    wake.set()
    return job


def listing(db, key):
    return [
        dict(r)
        for r in db.execute(
            """SELECT id,kind,state,total,progress,message,created FROM imports
                 WHERE sheet_id=? ORDER BY rowid DESC LIMIT 12""",
            (key,),
        )
    ]


def one():
    from backend.worksheet_api import _read_volumes

    with project_store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        work = db.execute(
            "SELECT * FROM imports WHERE state IN ('running','queued') ORDER BY rowid LIMIT 1"
        ).fetchone()
        if work is None:
            return False
        job = work["id"]
        db.execute("UPDATE imports SET state='running',progress=0 WHERE id=?", (job,))
    try:

        def progress(index):
            with project_store.connection() as db:
                workspace.require_role(
                    db, work["sheet_id"], work["actor"], {"owner", "editor"}
                )
                if not db.execute(
                    "SELECT 1 FROM accounts WHERE name=? AND digest IS NOT NULL",
                    (work["actor"],),
                ).fetchone():
                    raise HTTPException(403, "上传成员的访问权限已撤销。")
                db.execute("UPDATE imports SET progress=? WHERE id=?", (index, job))

        progress(0)
        with project_store.connection() as db:
            raw_files = [
                (r["name"], r["original"])
                for r in db.execute(
                    "SELECT name,original FROM import_files WHERE job_id=? ORDER BY seq",
                    (job,),
                )
            ]
        name, raw, blocks = _read_volumes(raw_files, progress)
        save = (
            sheets.add_supplement
            if work["kind"] == "supplements"
            else sheets.add_document
        )
        save(
            work["sheet_id"],
            work["actor"],
            name,
            raw,
            blocks,
            work["base_revision"],
            job,
        )
    except (DocumentReadError, HTTPException, sheets.ReviewConflict) as exc:
        detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
        fail(job, detail or "版本已变更，请刷新项目并重新选择文件。")
    except Exception:
        log.exception("项目文件导入失败")
        fail(job, "文件处理失败，请核对文件后重新上传。")
    return True


def fail(job, message):
    with project_store.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "UPDATE imports SET state='failed',message=? WHERE id=?", (message, job)
        )
        db.execute("DELETE FROM import_files WHERE job_id=?", (job,))


def worker(stop, kind, process):
    lock = FileLock(str(project_store.OUTPUT_DIR / f".{kind}-worker.lock"), timeout=0)
    while not stop.is_set():
        try:
            with lock:
                if process():
                    continue
        except Timeout:
            pass
        except Exception:
            log.exception("暂时无法取得项目导入任务")
        wake.wait(2)
        wake.clear()


@asynccontextmanager
async def lifespan(app):
    stop = Event()
    from backend.services import analysis_jobs

    threads = [
        Thread(
            target=worker,
            args=(stop, kind, process),
            daemon=True,
            name="bidpilot-" + kind,
        )
        for kind, process in (("import", one), ("analysis", analysis_jobs.one))
    ]
    for thread in threads:
        thread.start()
    try:
        yield
    finally:
        stop.set()
        wake.set()
        for thread in threads:
            thread.join(timeout=2)
