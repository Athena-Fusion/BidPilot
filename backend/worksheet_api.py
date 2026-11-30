"""Project access, versioned documents and human review API."""

from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_STORED
from typing import Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Header, UploadFile
from fastapi.responses import Response, JSONResponse
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from backend.config import MAX_UPLOAD_SIZE_BYTES
from backend.services import worksheet_service as sheets, workspace, import_queue
from backend.services.document_loader import DocumentLoader, DocumentReadError

router = APIRouter(prefix="/api")
member = Depends(workspace.identity)


class WorksheetRequest(BaseModel):
    tender_id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=512)
    filename: str = Field("", max_length=512)


class MemberRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    role: Literal["viewer", "editor"]


@router.get("/workspace/me")
def me(actor=member):
    return {"name": workspace.signed_in(actor)}


@router.get("/worksheets")
def projects(actor=member):
    workspace.signed_in(actor)
    with sheets.connection() as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT id,title,tender_id,role FROM worksheets JOIN members ON id=sheet_id WHERE name=? ORDER BY worksheets.rowid DESC",
                (actor,),
            )
        ]


@router.put("/worksheets/{sheet_id}")
def create_worksheet(sheet_id: UUID, req: WorksheetRequest, actor=member):
    from backend.main import _uploaded_file_path

    key = str(sheet_id)
    workspace.signed_in(actor)
    with sheets.connection() as db:
        exists = db.execute(
            "SELECT tender_id FROM worksheets WHERE id=?", (key,)
        ).fetchone()
        if exists:
            workspace.require_role(db, key, actor, {"owner"})
            if exists[0] != req.tender_id:
                raise HTTPException(409, "该响应表已属于另一个项目。")
            return sheets.read(key, actor)
    workspace.authorize_upload(req.tender_id, actor)
    try:
        path = (
            _uploaded_file_path(req.tender_id)
            if req.tender_id.startswith("upload_")
            else DocumentLoader.sample_path(req.tender_id)
        )
        filename = (
            Path(req.filename).name
            if req.tender_id.startswith("upload_") and req.filename
            else path.name
        )
        if req.tender_id.startswith("upload_"):
            with sheets.connection() as db:
                registered = db.execute(
                    "SELECT filename FROM upload_names WHERE id=?", (req.tender_id,)
                ).fetchone()
            if registered:
                filename = registered[0]
        original = path.read_bytes()
        sheets.create(
            key,
            req.tender_id,
            req.title,
            filename,
            sheets.cached_blocks(path, original),
            original,
            actor,
        )
        return sheets.read(key, actor)
    except DocumentReadError as exc:
        raise HTTPException(422, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, "未找到原文件，请重新上传。") from exc
    except sheets.ReviewConflict as exc:
        raise HTTPException(409, "该响应表已属于另一个项目。") from exc


@router.get("/worksheets/{sheet_id}")
def get_worksheet(sheet_id: UUID, actor=member):
    key = str(sheet_id)
    # A pristine legacy sample link may open a fresh browser-only demo.
    # Never send legacy titles, notes, source bytes or access to uploaded documents.
    with sheets.connection() as db:
        legacy = db.execute(
            """SELECT tender_id FROM worksheets WHERE id=? AND tender_id IN ('sample_001','sample_002','sample_003')
            AND NOT EXISTS (SELECT 1 FROM members WHERE sheet_id=worksheets.id)
            AND NOT EXISTS (SELECT 1 FROM reviews WHERE sheet_id=worksheets.id)""",
            (key,),
        ).fetchone()
    if legacy:
        return {"demo_sample": legacy[0]}
    return sheets.read(key, actor)


@router.put("/worksheets/{sheet_id}/rows/{block_id}")
def save_review(sheet_id: UUID, block_id: int, req: sheets.Review, actor=member):
    try:
        return sheets.save(str(sheet_id), block_id, req, actor)
    except KeyError as exc:
        raise HTTPException(404, "未找到响应条款。") from exc
    except sheets.ReviewConflict as exc:
        raise HTTPException(
            409, "这条记录已被其他人更新，请对照最新内容后保存。"
        ) from exc


def attachment(filename, data):
    return Response(
        data,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": "attachment; filename*=UTF-8''"
            + quote(filename, safe=""),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/worksheets/{sheet_id}/original")
def source(sheet_id: UUID, actor=member):
    return attachment(*sheets.source_file(str(sheet_id), actor))


async def _upload_project_file(sheet_id, files, base_revision, actor, save, prefer):
    key = str(sheet_id)
    with sheets.connection() as db:
        workspace.require_role(db, key, actor, {"owner", "editor"})
    try:
        if not 1 <= len(files) <= 32:
            raise HTTPException(422, "同一版本支持 1 至 32 份文件。")
        if sum(f.size or 0 for f in files) > 200 * 1024 * 1024:
            raise HTTPException(413, "同一版本的文件合计不能超过 200 MB。")
        contents = []
        total = 0
        for f in files:
            name = Path((f.filename or "").replace("\\", "/")).name
            if (
                len(name) > 250
                or Path(name).suffix.lower() not in DocumentLoader.SUPPORTED_EXTENSIONS
            ):
                raise HTTPException(422, "项目文件支持 PDF、DOCX、TXT 和 Markdown。")
            if f.size is not None and f.size > MAX_UPLOAD_SIZE_BYTES:
                raise HTTPException(413, "单份文件超过工作区上传上限。")
            raw = await f.read(MAX_UPLOAD_SIZE_BYTES + 1)
            total += len(raw)
            if len(raw) > MAX_UPLOAD_SIZE_BYTES or total > 200 * 1024 * 1024:
                raise HTTPException(413, "文件超过上传上限。")
            contents.append((name, raw))
        if prefer == "respond-async":
            kind="documents" if save is sheets.add_document else "supplements"
            job=await run_in_threadpool(import_queue.enqueue,key,actor,kind,base_revision,contents)
            return JSONResponse({"job":job},status_code=202)
        name, raw, blocks = await run_in_threadpool(_read_volumes, contents)
        revision = await run_in_threadpool(
            save, key, actor, name, raw, blocks, base_revision
        )
        return {"revision": revision}
    except DocumentReadError as exc:
        raise HTTPException(422, str(exc)) from exc
    except sheets.ReviewConflict as exc:
        raise HTTPException(409, "文件版本已变更，请刷新项目后重试。") from exc
    finally:
        for f in files:
            await f.close()


def _read_volumes(contents,progress=None):
    if len(contents) == 1:
        name, raw = contents[0]
        return name, raw, sheets.cached_blocks(Path(name), raw)
    combined = []
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_STORED) as packet:
        for number, (name, raw) in enumerate(contents, 1):
            try:
                blocks = sheets.cached_blocks(Path(name), raw)
            except DocumentReadError as exc:
                raise DocumentReadError(f"分册 {number}（{name}）：{exc}") from exc
            for block in blocks:
                block.location = f"分册 {number} · {block.location}"
                block.volume = number
                block.volume_name = name
            combined.extend(blocks)
            if progress:
                progress(number)
            packet.writestr(ZipInfo(f"{number:02d}/{name}"), raw)
    return f"投标成稿（{len(contents)}册）.zip", buffer.getvalue(), combined


@router.post("/worksheets/{sheet_id}/documents")
async def upload_bid(
    sheet_id: UUID,
    file: list[UploadFile] = File(...),
    base_revision: int = Form(ge=0),
    actor=member,
    prefer: str = Header(default=""),
):
    return await _upload_project_file(
        sheet_id, file, base_revision, actor, sheets.add_document,prefer
    )


@router.get("/worksheets/{sheet_id}/documents/{revision}/volumes/{volume}/original")
def volume_source(sheet_id: UUID, revision: int, volume: int, actor=member):
    name, data = sheets.document(str(sheet_id), revision, actor, original=True)
    if name.endswith(".zip") and volume > 0:
        with ZipFile(BytesIO(data)) as packet:
            names = packet.namelist()
            if volume <= len(names):
                item = names[volume - 1]
                return attachment(Path(item).name, packet.read(item))
    raise HTTPException(404, "未找到该分册。")


@router.post("/worksheets/{sheet_id}/supplements")
async def upload_supplement(
    sheet_id: UUID,
    file: UploadFile = File(...),
    base_revision: int = Form(ge=0),
    actor=member,
    prefer: str = Header(default=""),
):
    return await _upload_project_file(
        sheet_id, [file], base_revision, actor, sheets.add_supplement,prefer
    )


@router.get("/worksheets/{sheet_id}/supplements/{revision}/original")
def supplement_source(sheet_id: UUID, revision: int, actor=member):
    return attachment(*sheets.supplement_file(str(sheet_id), revision, actor))


@router.get("/worksheets/{sheet_id}/documents/{revision}")
def get_document(sheet_id: UUID, revision: int, actor=member):
    return sheets.document(str(sheet_id), revision, actor)


@router.get("/worksheets/{sheet_id}/documents/{revision}/original")
def original_document(sheet_id: UUID, revision: int, actor=member):
    return attachment(*sheets.document(str(sheet_id), revision, actor, original=True))


@router.put("/worksheets/{sheet_id}/members")
def set_member(sheet_id: UUID, req: MemberRequest, actor=member):
    key = str(sheet_id)
    with sheets.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        workspace.require_role(db, key, actor, {"owner"})
        if not db.execute(
            "SELECT 1 FROM accounts WHERE name=? AND digest IS NOT NULL", (req.name,)
        ).fetchone():
            raise HTTPException(422, "未找到有效的工作区成员，请核对姓名。")
        old = db.execute(
            "SELECT role FROM members WHERE sheet_id=? AND name=?", (key, req.name)
        ).fetchone()
        if old and old[0] == "owner":
            raise HTTPException(422, "项目所有者的权限不能在此修改。")
        db.execute(
            "INSERT INTO members VALUES (?,?,?) ON CONFLICT(sheet_id,name) DO UPDATE SET role=excluded.role",
            (key, req.name, req.role),
        )
        if not old or old[0] != req.role:
            workspace.log_event(
                db, key, actor, "设置成员权限", detail=f"{req.name} · {req.role}"
            )
    return {"ok": True}


@router.delete("/worksheets/{sheet_id}/members/{name}")
def remove_member(sheet_id: UUID, name: str, actor=member):
    key = str(sheet_id)
    with sheets.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        workspace.require_role(db, key, actor, {"owner"})
        if name == actor:
            raise HTTPException(422, "项目所有者不能移除自己。")
        if db.execute(
            "DELETE FROM members WHERE sheet_id=? AND name=?", (key, name)
        ).rowcount:
            workspace.log_event(db, key, actor, "移除项目成员", detail=name)
    return {"ok": True}


@router.get("/worksheets/{sheet_id}/audit")
def history(
    sheet_id: UUID,
    before: int | None = None,
    block_id: int | None = Query(default=None, ge=0),
    actor=member,
):
    key = str(sheet_id)
    with sheets.connection() as db:
        workspace.project_role(db, key, actor)
        return [
            dict(r)
            for r in db.execute(
                """SELECT id,created,actor,action,block_id,detail FROM audit
            WHERE sheet_id=? AND (? IS NULL OR id<?) AND (? IS NULL OR block_id=?)
            ORDER BY id DESC LIMIT 50""",
                (key, before, before, block_id, block_id),
            )
        ]

@router.get("/worksheets/{sheet_id}/imports")
def import_status(sheet_id:UUID,actor=member):
    with sheets.connection() as db:
        workspace.project_role(db,str(sheet_id),actor)
        return import_queue.listing(db,str(sheet_id))
