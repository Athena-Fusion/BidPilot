"""BidPilot 后端主入口"""

import sys
import os
import uuid
import logging
import re
from pathlib import Path
from starlette.concurrency import run_in_threadpool


# Support both documented startup styles:
# 1. from project root: python -m uvicorn backend.main:app
# 2. from backend/: uvicorn main:app
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi import FastAPI, UploadFile, File, HTTPException, Depends, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware

from backend.config import (
    ANALYSIS_CACHE_MAX_ENTRIES,
    CORS_ORIGINS,
    MAX_UPLOAD_SIZE_BYTES,
    MOCK_MODE,
    MODEL_CONFIGURED,
    OUTPUT_DIR,
    VERSION,
)
from backend.models.schemas import (
    HealthResult,
    AnalyzeRequest,
    ExportRequest,
    SolutionRequest,
    ResponseTableRequest,
    ComplianceCheckRequest,
    UploadResult,
    AnalysisResult,
)
from fastapi.responses import FileResponse, JSONResponse, Response
from backend.services import worksheet_service, workspace, analysis_jobs
from backend.services.import_queue import lifespan
from backend.worksheet_api import router as worksheet_router
from backend.services.mock_data_service import MockDataService
from backend.services.tender_service import tender_service
from backend.services.document_loader import DocumentLoader, DocumentReadError
from backend.services.export_service import ExportService

# 配置日志
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s"
)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="BidPilot API",
    description="政企软件信息化投标智能Agent系统",
    version=VERSION,
    lifespan=lifespan,
)

app.include_router(worksheet_router)
app.add_middleware(GZipMiddleware, minimum_size=1500, compresslevel=4)

frontend_directory = os.environ.get("BIDPILOT_FRONTEND_DIR")
if frontend_directory:
    frontend_root = Path(frontend_directory).resolve(strict=True)
    if not (frontend_root / "index.html").is_file():
        raise RuntimeError("找不到构建后的前端首页。")
    app.mount(
        "/assets", StaticFiles(directory=frontend_root / "assets"), name="web-assets"
    )

    @app.get("/favicon.svg", include_in_schema=False)
    async def favicon():
        return FileResponse(frontend_root / "favicon.svg")


@app.middleware("http")
async def cache_policy(request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/") and request.headers.get("authorization"):
        response.headers["Cache-Control"] = "private, no-store"
    elif (
        frontend_directory
        and request.url.path.startswith("/assets/")
        and response.status_code == 200
    ):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    # BidPilot does not use browser cookies. Keeping this disabled makes a
    # wildcard public demo origin valid and avoids credential leakage.
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 上传文件临时目录
UPLOAD_DIR = Path(OUTPUT_DIR).parent / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)

# 存储最近的分析结果
_analysis_cache: dict[str, AnalysisResult] = {}
UPLOAD_ID_PATTERN = re.compile(r"^upload_(?:[0-9a-f]{8}|[0-9a-f]{32})$")


def _cache_result(result: AnalysisResult) -> None:
    """Keep in-memory analysis state bounded for long-running deployments."""
    _analysis_cache[result.task_id] = result
    while len(_analysis_cache) > ANALYSIS_CACHE_MAX_ENTRIES:
        _analysis_cache.pop(next(iter(_analysis_cache)))


def _write_upload(path, data):
    with os.fdopen(
        os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
    ) as stream:
        stream.write(data)


def _uploaded_file_path(tender_id: str) -> Path:
    """Find exactly the file created for a server-issued upload identifier."""
    if not UPLOAD_ID_PATTERN.fullmatch(tender_id):
        raise HTTPException(status_code=404, detail="未找到上传文件")
    matches = list(UPLOAD_DIR.glob(f"{tender_id}.*"))
    if len(matches) != 1 or not matches[0].is_file():
        raise HTTPException(status_code=404, detail="未找到上传文件")
    return matches[0]


@app.get("/", include_in_schema=False)
async def root():
    """Serve the private edition or the API landing page for a standalone backend."""
    if frontend_directory:
        return FileResponse(
            frontend_root / "index.html", headers={"Cache-Control": "no-cache"}
        )
    return {
        "name": "BidPilot API",
        "status": "ok",
        "docs": "/docs",
        "health": "/api/health",
    }


@app.get("/api/health", response_model=HealthResult)
async def health_check():
    """健康检查"""
    return HealthResult(
        status="ok",
        mock_mode=MOCK_MODE,
        version=VERSION,
        max_upload_bytes=MAX_UPLOAD_SIZE_BYTES,
        model_configured=MODEL_CONFIGURED,
    )


@app.get("/api/sample-tenders")
async def list_sample_tenders():
    """获取示例招标文件列表"""
    return MockDataService.get_all()


@app.post("/api/tenders/upload", response_model=UploadResult)
async def upload_tender(
    file: UploadFile = File(...), actor=Depends(workspace.identity)
):
    """上传招标文件"""
    try:
        workspace.signed_in(actor)
        # 检查文件格式
        ext = Path(file.filename or "").suffix.lower()
        if ext not in {".txt", ".md", ".docx", ".pdf"}:
            raise HTTPException(
                status_code=400,
                detail=f"不支持的文件格式: {ext}，支持格式: .txt, .md, .docx, .pdf",
            )

        declared_size = file.size
        if declared_size is not None and declared_size > MAX_UPLOAD_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"文件不能超过 {MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)} MB",
            )

        # 保存文件
        tender_id = f"upload_{uuid.uuid4().hex}"
        file_path = UPLOAD_DIR / f"{tender_id}{ext}"
        # Read one extra byte so clients without a Content-Length cannot
        # bypass the same server-side cap.
        content = await file.read(MAX_UPLOAD_SIZE_BYTES + 1)
        if len(content) > MAX_UPLOAD_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"文件不能超过 {MAX_UPLOAD_SIZE_BYTES // (1024 * 1024)} MB",
            )
        if not content:
            raise HTTPException(status_code=400, detail="上传文件不能为空")
        try:
            await run_in_threadpool(_write_upload, file_path, content)
            with worksheet_service.connection() as db:
                db.execute("INSERT INTO uploads VALUES (?,?)", (tender_id, actor))
                db.execute(
                    "INSERT INTO upload_names VALUES (?,?)",
                    (tender_id, Path(file.filename or file_path.name).name),
                )
        except Exception:
            file_path.unlink(missing_ok=True)
            raise
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("保存上传文件失败")
        raise HTTPException(status_code=500, detail="文件保存失败") from e
    finally:
        await file.close()

    return UploadResult(
        tender_id=tender_id, file_name=file.filename or "", status="uploaded"
    )


async def _analyze(
    tender_id: str, actor, job=None, *, local_only=False
) -> AnalysisResult:
    try:
        if not MOCK_MODE:
            workspace.signed_in(actor)
        workspace.authorize_upload(tender_id, actor)
        text = ""
        blocks = []
        if tender_id.startswith("upload_"):
            blocks = await DocumentLoader.upload_blocks(
                str(_uploaded_file_path(tender_id))
            )
            text = DocumentLoader.analysis_text(blocks)
        result = await tender_service.analyze(
            tender_id,
            text,
            persist_reports=actor is not None,
            blocks=blocks,
            local_only=local_only,
        )
    except DocumentReadError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="未找到招标文件") from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("分析步骤执行失败")
        raise HTTPException(status_code=500, detail="分析未完成，请重试。") from exc
    if actor:
        with worksheet_service.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if (
                job
                and not db.execute(
                    "SELECT 1 FROM accounts WHERE name=? AND digest IS NOT NULL",
                    (actor,),
                ).fetchone()
            ):
                raise HTTPException(403, "成员访问权限已撤销。")
            name = db.execute(
                "SELECT filename FROM upload_names WHERE id=?", (tender_id,)
            ).fetchone()
            if name:
                result.source_file_name = name[0]
            db.execute(
                "INSERT INTO analysis_results VALUES (?,?,?,?,?)",
                (
                    result.task_id,
                    tender_id,
                    actor,
                    workspace.now(),
                    result.model_dump_json(),
                ),
            )
            if job:
                db.execute(
                    "UPDATE analysis_jobs SET state='done',result_id=? WHERE id=?",
                    (result.task_id, job),
                )
    else:
        _cache_result(result)
    return result


@app.post("/api/tenders/analyze", response_model=AnalysisResult)
async def analyze_tender(
    req: AnalyzeRequest,
    actor=Depends(workspace.identity),
    prefer: str = Header(default=""),
):
    local_only = (
        req.tender_id.startswith("upload_")
        if req.local_only is None
        else req.local_only
    )
    if prefer == "respond-async":
        return JSONResponse(
            {"job": analysis_jobs.enqueue(req.tender_id, actor, local_only)},
            status_code=202,
        )
    return await _analyze(req.tender_id, actor, local_only=local_only)


@app.get("/api/tenders/analysis-jobs")
def analysis_queue(actor=Depends(workspace.identity)):
    return analysis_jobs.history(actor)


@app.get("/api/tenders/analysis-jobs/{job}")
def analysis_status(job: str, actor=Depends(workspace.identity)):
    found = analysis_jobs.history(actor, job)
    if not found:
        raise HTTPException(404, "未找到该成员的分析任务。")
    return found[0]


def _saved_analysis(task_id, actor):
    if not task_id:
        return None
    with worksheet_service.connection() as db:
        row = db.execute(
            "SELECT owner,data FROM analysis_results WHERE id=?", (task_id,)
        ).fetchone()
        if row:
            if row["owner"] != actor:
                raise HTTPException(404, "未找到该成员的分析结果。")
            return AnalysisResult.model_validate_json(row["data"])
    return _analysis_cache.get(task_id)


@app.get("/api/tenders/analyses")
def list_analyses(actor=Depends(workspace.identity)):
    workspace.signed_in(actor)
    with worksheet_service.connection() as db:
        return [
            dict(r)
            for r in db.execute(
                "SELECT id,tender_id,created,json_extract(data,'$.tender_name') AS title FROM analysis_results WHERE owner=? ORDER BY rowid DESC LIMIT 100",
                (actor,),
            )
        ]


@app.get("/api/tenders/analyses/{task_id}", response_model=AnalysisResult)
def retrieve_analysis(task_id: str, actor=Depends(workspace.identity)):
    workspace.signed_in(actor)
    result = _saved_analysis(task_id, actor)
    if not result:
        raise HTTPException(404, "未找到该成员的分析结果。")
    return result


async def _get_analysis(task_id: str, tender_id: str, actor) -> AnalysisResult:
    result = _saved_analysis(task_id, actor)
    if result and (not tender_id or result.tender_id == tender_id):
        workspace.authorize_upload(result.tender_id, actor)
        return result
    if tender_id:
        workspace.authorize_upload(tender_id, actor)
        if actor:
            with worksheet_service.connection() as db:
                row = db.execute(
                    "SELECT data FROM analysis_results WHERE owner=? AND tender_id=? ORDER BY rowid DESC LIMIT 1",
                    (actor, tender_id),
                ).fetchone()
            if row:
                return AnalysisResult.model_validate_json(row["data"])
        return await _analyze(
            tender_id, actor, local_only=tender_id.startswith("upload_")
        )
    raise HTTPException(status_code=404, detail="未找到分析结果，请重新分析")


@app.post("/api/bid/solution")
async def generate_solution(req: SolutionRequest, actor=Depends(workspace.identity)):
    result = await _get_analysis(req.task_id, req.tender_id, actor)
    return {"solution": result.solution.model_dump()}


@app.post("/api/bid/response-table")
async def generate_response_table(
    req: ResponseTableRequest, actor=Depends(workspace.identity)
):
    result = await _get_analysis(req.task_id, req.tender_id, actor)
    return {"response_tables": result.response_tables.model_dump()}


@app.post("/api/bid/compliance-check")
async def compliance_check(
    req: ComplianceCheckRequest, actor=Depends(workspace.identity)
):
    result = await _get_analysis(req.task_id, req.tender_id, actor)
    return {"compliance": result.compliance.model_dump()}


@app.post("/api/export/markdown")
async def export_markdown(req: ExportRequest, actor=Depends(workspace.identity)):
    """导出Markdown报告"""
    result = _saved_analysis(req.task_id, actor)
    if not result:
        raise HTTPException(status_code=404, detail="未找到分析结果，请先执行分析")

    workspace.authorize_upload(result.tender_id, actor)
    try:
        exported = await ExportService.export_reports(
            req.task_id, result.reports.model_dump(), req.report_type
        )
        if not exported:
            raise HTTPException(
                status_code=404, detail=f"未找到匹配的报告类型: {req.report_type}"
            )
        return {"status": "ok", "files": [{"name": f["name"]} for f in exported]}
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("报告导出失败")
        raise HTTPException(500, "报告导出失败，请重试。") from e


@app.post("/api/export/docx")
async def export_docx(req: ExportRequest, actor=Depends(workspace.identity)):
    """Download an editable Word draft of the saved analysis reports."""
    result = _saved_analysis(req.task_id, actor)
    if not result and req.tender_id:
        result = await _get_analysis(req.task_id, req.tender_id, actor)
    if not result:
        raise HTTPException(
            status_code=404, detail="未找到分析结果，请重新打开已保存的分析。"
        )
    workspace.authorize_upload(result.tender_id, actor)
    try:
        data = await run_in_threadpool(
            ExportService.export_docx, result.reports.model_dump(), result.tender_name
        )
        return Response(
            data,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers={
                "Cache-Control": "private, no-store",
                "Content-Disposition": 'attachment; filename="bid-workbook.docx"',
            },
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OSError as exc:
        logger.exception("Word 导出失败")
        raise HTTPException(status_code=500, detail="Word 导出失败，请重试。") from exc


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
