"""Archive tender and bid originals, their evidence references and review history."""

import hashlib
import json
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator

from backend.services.project_store import connection
from backend.services.workspace import log_event, project_role, require_role
from backend.services.document_loader import DocumentLoader, SourceBlock


class Evidence(BaseModel):
    revision: int = Field(ge=1)
    block: int = Field(ge=0)


class Review(BaseModel):
    owner: str = Field("", max_length=120)
    status: Literal["待核验", "核验中", "需补材料", "已核验"] = "待核验"
    note: str = Field("", max_length=4000)
    scoring: str | None = Field(None, max_length=8000)
    rejection: str | None = Field(None, max_length=8000)
    materials: str | None = Field(None, max_length=8000)
    evidence: list[Evidence] = Field(default_factory=list, max_length=50)
    source_revision: int = Field(0, ge=0)
    superseded_by: int | None = Field(None, ge=0)
    exemption: str = Field("", max_length=500)
    version: int = Field(0, ge=0)

    @model_validator(mode="after")
    def check_evidence(self):
        refs = {(e.revision, e.block) for e in self.evidence}
        if len(refs) != len(self.evidence):
            raise ValueError("重复的佐证位置")
        if self.evidence and self.exemption.strip():
            raise ValueError("已有成稿佐证时无需填写豁免原因")
        return self


class ReviewConflict(Exception):
    pass


def create(
    sheet_id: str,
    tender_id: str,
    title: str,
    filename: str,
    blocks: list[SourceBlock],
    original: bytes,
    actor: str,
):
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute(
            "SELECT tender_id FROM worksheets WHERE id=?", (sheet_id,)
        ).fetchone()
        if existing:
            require_role(db, sheet_id, actor, {"owner"})
            if existing[0] != tender_id:
                raise ReviewConflict()
            return
        db.execute(
            "INSERT INTO worksheets VALUES (?,?,?,?,?,?,?)",
            (
                sheet_id,
                tender_id,
                title,
                filename,
                serialize_blocks(blocks),
                len(blocks),
                original,
            ),
        )
        db.execute("INSERT INTO members VALUES (?,?, 'owner')", (sheet_id, actor))
        log_event(db, sheet_id, actor, "创建项目")


def serialize_blocks(blocks):
    return json.dumps(
        [b.model_dump(exclude_none=True) for b in blocks], ensure_ascii=False
    )


def cached_blocks(path, raw):
    key = (hashlib.sha256(raw).hexdigest(), Path(path).suffix.lower(), 2)
    with connection() as db:
        row = db.execute(
            "SELECT blocks FROM parsed_documents WHERE digest=? AND kind=? AND parser_version=?",
            key,
        ).fetchone()
    if row:
        return [SourceBlock.model_validate(b) for b in json.loads(row[0])]
    blocks = DocumentLoader.read_blocks(Path(path), raw)
    encoded = serialize_blocks(blocks)
    with connection() as db:
        db.execute(
            "INSERT OR IGNORE INTO parsed_documents VALUES (?,?,?,?)", (*key, encoded)
        )
    return blocks


def read(sheet_id: str, actor: str | None) -> dict:
    from backend.services.import_queue import listing
    from backend.services.source_clauses import annotate_source_blocks

    with connection() as db:
        db.execute("BEGIN")
        role = project_role(db, sheet_id, actor)
        row = db.execute(
            "SELECT id,tender_id,title,filename,blocks FROM worksheets WHERE id=?",
            (sheet_id,),
        ).fetchone()
        docs = db.execute(
            "SELECT revision,filename,block_count FROM bid_documents WHERE sheet_id=? ORDER BY revision DESC",
            (sheet_id,),
        ).fetchall()
        return {
            **dict(row),
            "role": role,
            "imports": listing(db, sheet_id),
            "blocks": annotate_source_blocks(json.loads(row["blocks"])),
            "documents": [dict(d) for d in docs],
            "supplements": [
                dict(r)
                for r in db.execute(
                    "SELECT revision,filename,start_block FROM supplements WHERE sheet_id=? ORDER BY revision DESC",
                    (sheet_id,),
                )
            ],
            "members": [
                dict(r)
                for r in db.execute(
                    "SELECT name,role FROM members WHERE sheet_id=? ORDER BY name",
                    (sheet_id,),
                )
            ],
            "reviews": {
                r["block_id"]: Review.model_validate_json(r["data"]).model_dump()
                for r in db.execute(
                    "SELECT block_id,data FROM reviews WHERE sheet_id=?", (sheet_id,)
                )
            },
        }


def source_file(sheet_id, actor):
    with connection() as db:
        project_role(db, sheet_id, actor)
        row = db.execute(
            "SELECT filename,original FROM worksheets WHERE id=?", (sheet_id,)
        ).fetchone()
        return row["filename"], row["original"]


def save(sheet_id: str, block_id: int, incoming: Review, actor: str) -> Review:
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        require_role(db, sheet_id, actor, {"owner", "editor"})
        sheet = db.execute(
            "SELECT block_count FROM worksheets WHERE id=?", (sheet_id,)
        ).fetchone()
        if not 0 <= block_id < sheet[0]:
            raise KeyError(sheet_id)
        row = db.execute(
            "SELECT data FROM reviews WHERE sheet_id=? AND block_id=?",
            (sheet_id, block_id),
        ).fetchone()
        current = Review.model_validate_json(row[0]) if row else Review()
        unchanged = current.model_dump(exclude={"version"}) == incoming.model_dump(
            exclude={"version"}
        )
        if not unchanged and current.version != incoming.version:
            raise ReviewConflict()
        versions = {
            r[0]: r[1]
            for r in db.execute(
                "SELECT revision,block_count FROM bid_documents WHERE sheet_id=?",
                (sheet_id,),
            )
        }
        for e in incoming.evidence:
            if e.block >= versions.get(e.revision, 0):
                raise HTTPException(422, "佐证位置不属于本项目的投标成稿。")
        if incoming.status == "已核验":
            latest_source = db.execute(
                "SELECT coalesce(max(revision),0) FROM supplements WHERE sheet_id=?",
                (sheet_id,),
            ).fetchone()[0]
            if incoming.source_revision != latest_source:
                raise HTTPException(
                    412,
                    "招标补遗有更新。请对照最新补遗，再确认核验状态。",
                )
        if incoming.superseded_by is not None:
            starts = [
                r[0]
                for r in db.execute(
                    "SELECT start_block FROM supplements WHERE sheet_id=?", (sheet_id,)
                )
            ]
            if not (
                any(block_id < start <= incoming.superseded_by for start in starts)
                and incoming.superseded_by < sheet[0]
            ):
                raise HTTPException(422, "替代依据必须来自本项目中较晚的一份补遗。")
        if (
            incoming.status == "已核验"
            and incoming.superseded_by is None
            and not incoming.exemption.strip()
        ):
            if not incoming.evidence or any(
                e.revision != max(versions, default=0) for e in incoming.evidence
            ):
                raise HTTPException(
                    422, "请关联当前版投标成稿中的佐证，或说明本条为何无需成稿佐证。"
                )
        if unchanged:
            return current
        updated = incoming.model_copy(update={"version": current.version + 1})
        db.execute(
            "INSERT OR REPLACE INTO reviews VALUES (?,?,?)",
            (sheet_id, block_id, updated.model_dump_json()),
        )
        log_event(db, sheet_id, actor, "保存核验", block_id, updated.model_dump_json())
        return updated


def finish_import(db, job, revision):
    if job is not None:
        if not db.execute(
            "SELECT 1 FROM imports i JOIN accounts a ON i.actor=a.name WHERE i.id=? AND a.digest IS NOT NULL",
            (job,),
        ).fetchone():
            raise HTTPException(403, "上传成员的访问权限已撤销。")
        db.execute(
            "UPDATE imports SET state='done',progress=total,message=? WHERE id=?",
            (f"版本 {revision}", job),
        )
        db.execute("DELETE FROM import_files WHERE job_id=?", (job,))
    return revision


def add_document(sheet_id, actor, filename, raw, blocks, base_revision, job=None):
    digest = hashlib.sha256(raw).hexdigest()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        require_role(db, sheet_id, actor, {"owner", "editor"})
        last = db.execute(
            "SELECT revision,digest FROM bid_documents WHERE sheet_id=? ORDER BY revision DESC LIMIT 1",
            (sheet_id,),
        ).fetchone()
        revision = last[0] if last else 0
        if last and last[1] == digest:
            return finish_import(db, job, revision)
        if base_revision != revision:
            raise ReviewConflict()
        revision += 1
        db.execute(
            "INSERT INTO bid_documents VALUES (?,?,?,?,?,?,?)",
            (
                sheet_id,
                revision,
                filename,
                digest,
                serialize_blocks(blocks),
                len(blocks),
                raw,
            ),
        )
        # Preserve old evidence and force a new human decision for a different final bid.
        rows = db.execute(
            "SELECT block_id,data FROM reviews WHERE sheet_id=?", (sheet_id,)
        ).fetchall()
        for row in rows:
            review = Review.model_validate_json(row["data"])
            if (
                review.status == "已核验"
                and not review.exemption.strip()
                and review.superseded_by is None
            ):
                review.status = "核验中"
                review.version += 1
                db.execute(
                    "UPDATE reviews SET data=? WHERE sheet_id=? AND block_id=?",
                    (review.model_dump_json(), sheet_id, row["block_id"]),
                )
                log_event(
                    db,
                    sheet_id,
                    actor,
                    "成稿换版待复核",
                    row["block_id"],
                    review.model_dump_json(),
                )
        log_event(
            db, sheet_id, actor, "上传投标成稿", detail=f"V{revision} · {filename}"
        )
        return finish_import(db, job, revision)


def document(sheet_id, revision, actor, original=False):
    with connection() as db:
        project_role(db, sheet_id, actor)
        columns = "filename,original" if original else "filename,blocks"
        row = db.execute(
            f"SELECT {columns} FROM bid_documents WHERE sheet_id=? AND revision=?",
            (sheet_id, revision),
        ).fetchone()
        if not row:
            raise HTTPException(404, "未找到该版投标成稿。")
        return (
            (row[0], row[1])
            if original
            else {
                "revision": revision,
                "filename": row[0],
                "blocks": json.loads(row[1]),
            }
        )


def add_supplement(sheet_id, actor, filename, raw, blocks, base_revision, job=None):
    digest = hashlib.sha256(raw).hexdigest()
    with connection() as db:
        db.execute("BEGIN IMMEDIATE")
        require_role(db, sheet_id, actor, {"owner", "editor"})
        existing = db.execute(
            "SELECT revision FROM supplements WHERE sheet_id=? AND digest=?",
            (sheet_id, digest),
        ).fetchone()
        if existing:
            return finish_import(db, job, existing[0])
        latest = db.execute(
            "SELECT coalesce(max(revision),0) FROM supplements WHERE sheet_id=?",
            (sheet_id,),
        ).fetchone()[0]
        if base_revision != latest:
            raise ReviewConflict()
        seq = latest + 1
        row = db.execute(
            "SELECT blocks FROM worksheets WHERE id=?", (sheet_id,)
        ).fetchone()
        combined = json.loads(row[0])
        db.execute(
            "INSERT INTO supplements VALUES (?,?,?,?,?,?)",
            (sheet_id, seq, filename, digest, len(combined), raw),
        )
        for b in blocks:
            combined.append(
                {
                    **b.model_dump(exclude_none=True),
                    "supplement": seq,
                    "location": f"补遗 {seq} · {b.location}",
                }
            )
        db.execute(
            "UPDATE worksheets SET blocks=?,block_count=? WHERE id=?",
            (json.dumps(combined, ensure_ascii=False), len(combined), sheet_id),
        )
        for r in db.execute(
            "SELECT block_id,data FROM reviews WHERE sheet_id=?", (sheet_id,)
        ).fetchall():
            review = Review.model_validate_json(r["data"])
            if review.status == "已核验":
                review.status = "核验中"
                review.version += 1
                db.execute(
                    "UPDATE reviews SET data=? WHERE sheet_id=? AND block_id=?",
                    (review.model_dump_json(), sheet_id, r["block_id"]),
                )
                log_event(
                    db,
                    sheet_id,
                    actor,
                    "新增补遗待复核",
                    r["block_id"],
                    review.model_dump_json(),
                )
        log_event(
            db, sheet_id, actor, "追加招标补遗", detail=f"补遗 {seq} · {filename}"
        )
        return finish_import(db, job, seq)


def supplement_file(sheet_id, revision, actor):
    with connection() as db:
        project_role(db, sheet_id, actor)
        row = db.execute(
            "SELECT filename,original FROM supplements WHERE sheet_id=? AND revision=?",
            (sheet_id, revision),
        ).fetchone()
        if not row:
            raise HTTPException(404, "未找到招标补遗。")
        return row[0], row[1]
