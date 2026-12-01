"""BidPilot 后端测试"""
import pytest
from httpx import AsyncClient, ASGITransport
from backend import main as main_module
from backend.main import app
from backend.services.export_service import ExportService


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_health():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/api/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["mock_mode"] is True


@pytest.mark.anyio
async def test_sample_tenders():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.get("/api/sample-tenders")
        assert resp.status_code == 200
        data = resp.json()
        assert len(data) == 3
        assert data[0]["id"] == "sample_001"


@pytest.mark.anyio
async def test_analyze():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.post("/api/tenders/analyze", json={"tender_id": "sample_001"})
        assert resp.status_code == 200
        data = resp.json()
        assert data["task_id"].startswith("analysis_")
        assert data["tender_id"] == "sample_001"
        assert data["mode"] == "mock"
        assert len(data["agent_trace"]) == 10
        assert data["basic_info"]["project_name"] != ""
        assert len(data["risks"]) > 0
        assert len(data["requirements"]) > 0
        assert len(data["reports"]["files"]) == 8
        assert "technical_response_table.md" in [f["name"] for f in data["reports"]["files"]]
        assert "deviation_table.md" in [f["name"] for f in data["reports"]["files"]]

        export_resp = await ac.post("/api/export/markdown", json={"task_id": data["task_id"], "report_type": "technical_response_table"})
        assert export_resp.status_code == 200
        exported = export_resp.json()
        assert [f["name"] for f in exported["files"]] == ["technical_response_table.md"]

        missing_report_resp = await ac.post("/api/export/markdown", json={"task_id": data["task_id"], "report_type": "missing_report"})
        assert missing_report_resp.status_code == 404


@pytest.mark.anyio
async def test_unknown_sample_returns_404():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.post("/api/tenders/analyze", json={"tender_id": "sample_missing"})
        assert resp.status_code == 404


@pytest.mark.anyio
async def test_upload_and_analyze_text_tender(private_client):
    transport = ASGITransport(app=app)
    async with private_client(transport=transport, base_url="http://test") as ac:
        upload = await ac.post(
            "/api/tenders/upload",
            files={"file": ("tender.txt", "项目名称：上传测试项目\n采购人：测试单位", "text/plain")},
        )
        assert upload.status_code == 200
        tender_id = upload.json()["tender_id"]
        assert tender_id.startswith("upload_")

        analysis = await ac.post("/api/tenders/analyze", json={"tender_id": tender_id})
        assert analysis.status_code == 200
        assert analysis.json()["tender_id"] == tender_id


@pytest.mark.anyio
async def test_upload_rejects_empty_file_and_ambiguous_id(private_client):
    transport = ASGITransport(app=app)
    async with private_client(transport=transport, base_url="http://test") as ac:
        empty_upload = await ac.post(
            "/api/tenders/upload",
            files={"file": ("empty.txt", b"", "text/plain")},
        )
        assert empty_upload.status_code == 400

        ambiguous_id = await ac.post("/api/tenders/analyze", json={"tender_id": "upload_"})
        assert ambiguous_id.status_code == 404


@pytest.mark.anyio
async def test_upload_rejects_files_over_configured_limit(monkeypatch, private_client):
    monkeypatch.setattr(main_module, "MAX_UPLOAD_SIZE_BYTES", 4)
    transport = ASGITransport(app=app)
    async with private_client(transport=transport, base_url="http://test") as ac:
        upload = await ac.post(
            "/api/tenders/upload",
            files={"file": ("large.txt", b"12345", "text/plain")},
        )
        assert upload.status_code == 413


def test_export_only_accepts_plain_markdown_filenames():
    assert ExportService._safe_report_name("analysis.md") == "analysis.md"
    assert ExportService._safe_report_name("../analysis.md") is None
    assert ExportService._safe_report_name("analysis.txt") is None


@pytest.fixture
def isolated_files(tmp_path, monkeypatch):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    monkeypatch.setattr(main_module, "UPLOAD_DIR", uploads)
    monkeypatch.setattr("backend.services.export_service.OUTPUT_DIR", tmp_path / "outputs")
    monkeypatch.setattr(main_module, "_analysis_cache", {})
    return tmp_path


@pytest.mark.anyio
@pytest.mark.parametrize("filename,content", [
    ("blank.md", "  \n\t"), ("broken.pdf", b"invalid PDF"),
    ("broken.docx", b"invalid DOCX"), ("encoding.txt", b"\xff\xfa"),
])
async def test_unreadable_documents_do_not_generate_reports(isolated_files, filename, content, private_client):
    async with private_client(transport=ASGITransport(app=app), base_url="http://test/api") as client:
        upload = await client.post("tenders/upload", files={"file": (filename, content)})
        response = await client.post("tenders/analyze", json={"tender_id": upload.json()["tender_id"]})
    assert response.status_code == 422
    assert response.json()["detail"]
    assert not main_module._analysis_cache
    assert not (isolated_files / "outputs").exists()


@pytest.mark.anyio
async def test_table_only_docx_keeps_source_data_and_recovers_after_cache_loss(isolated_files, private_client):
    from io import BytesIO
    from docx import Document

    doc = Document()
    table = doc.add_table(rows=0, cols=2)
    for key, value in [("项目名称", "智慧园区测试"), ("历史业绩", "350万元"), ("项目预算", "12.50万元"),
                       ("付款方式", "验收后支付"), ("投标保证金", "免收")]:
        key_cell, value_cell = table.add_row().cells
        key_cell.text, value_cell.text = key, value
    doc.add_paragraph("★系统须支持5000个并发用户")
    content = BytesIO()
    doc.save(content)
    async with private_client(transport=ASGITransport(app=app), base_url="http://test/api") as client:
        upload = await client.post("tenders/upload", files={"file": ("test.docx", content.getvalue())})
        tid = upload.json()["tender_id"]
        response = await client.post("tenders/analyze", json={"tender_id": tid})
        assert response.status_code == 200
        result = response.json()
        assert result["basic_info"]["budget"] == "12.50万元"
        assert result["requirements"] == []
        assert result["scoring"]["items"] == []
        assert "350万元" not in result["strategy"]["price_suggestion"]
        assert "480万元" not in str(result["solution"])
        assert result["compliance"]["pass_rate"] == "待人工核验"
        assert not any("保证金" in issue["item"] for issue in result["compliance"]["critical_issues"])
        rows = result["response_tables"]["technical_response"]
        assert "5000" in rows[0]["tender_requirement"]
        assert rows[0]["deviation"] == "需人工确认"
        assert result["business_response"]["items"][0]["requirement"] == "验收后支付"
        for path, key in [("solution", "solution"), ("response-table", "response_tables"), ("compliance-check", "compliance")]:
            main_module._analysis_cache.clear()
            recovered = await client.post(f"bid/{path}", json={"task_id": result["task_id"], "tender_id": tid})
            assert recovered.status_code == 200
            assert recovered.json()[key] == result[key]


@pytest.mark.anyio
async def test_scoring_conflict_is_visible_in_report(isolated_files):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api") as client:
        for unknown in ["", "sample", "not_sample_001"]:
            assert (await client.post("tenders/analyze", json={"tender_id": unknown})).status_code == 404
        result = (await client.post("tenders/analyze", json={"tender_id": "sample_001"})).json()
        warning = result["scoring"]["warnings"][0]
        assert "60分" in warning and "70分" in warning
        assert warning in result["reports"]["files"][0]["content"]
        assert all("★系统须支持" not in r["requirement"] for r in result["requirements"])


@pytest.mark.anyio
@pytest.mark.parametrize("one_model_step,mode,expected", [(False, "mock", 9), (True, "mixed", 8)])
async def test_model_fallback_provenance(isolated_files, monkeypatch, one_model_step, mode, expected):
    from backend.agents import base_agent
    monkeypatch.setattr(base_agent, "MOCK_MODE", False)
    monkeypatch.setattr("backend.services.tender_service.MOCK_MODE", False)
    calls = []
    async def chat(prompt, system):
        calls.append(system)
        if one_model_step and len(calls) == 1:
            return '{"buyer":"某市行政审批服务局"}'
        return "invalid JSON" if len(calls) == 2 else ""
    monkeypatch.setattr(base_agent.llm_client, "chat", chat)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api") as client:
        result = (await client.post("tenders/analyze", json={"tender_id": "sample_003"})).json()
    assert len(calls) == 9
    assert result["mode"] == mode
    assert sum(step["status"] == "fallback" for step in result["agent_trace"]) == expected
    assert "规则" in result["reports"]["files"][0]["content"]


@pytest.mark.anyio
async def test_blank_pdf_and_legacy_utf16_upload(isolated_files, private_client):
    from io import BytesIO
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=600, height=800)
    pdf = BytesIO()
    writer.write(pdf)
    async with private_client(transport=ASGITransport(app=app), base_url="http://test/api") as client:
        upload = await client.post("tenders/upload", files={"file": ("扫描件.pdf", pdf.getvalue())})
        result = await client.post("tenders/analyze", json={"tender_id": upload.json()["tender_id"]})
        assert result.status_code == 422 and "OCR" in result.json()["detail"]
        (isolated_files / "uploads/upload_0123abcd.txt").write_text("项目名称：原有上传文件", encoding="utf-16")
        from backend.services import worksheet_service
        denied = await client.post("tenders/analyze", json={"tender_id": "upload_0123abcd"})
        assert denied.status_code == 404
        with worksheet_service.connection() as db:
            db.execute("INSERT INTO uploads VALUES (?,?)", ("upload_0123abcd","文件负责人"))
        legacy = await client.post("tenders/analyze", json={"tender_id": "upload_0123abcd"})
        assert legacy.json()["tender_name"] == "原有上传文件"


@pytest.mark.anyio
async def test_long_document_model_coverage(isolated_files, monkeypatch, private_client):
    from backend.agents import base_agent
    monkeypatch.setattr(base_agent, "MOCK_MODE", False)
    monkeypatch.setattr("backend.services.tender_service.MOCK_MODE", False)
    source = "项目名称：长文件\n开头字段" + ("甲" * 6000) + "文件中段" + ("乙" * 6000) + "末尾字段"
    covered = []
    async def chat(prompt, system):
        if "摘录助手" in system:
            covered.append(prompt)
            import json
            return json.dumps([word for word in ["开头字段", "文件中段", "末尾字段", "伪造的资格条件"] if word in prompt or word=="伪造的资格条件"],ensure_ascii=False)
        assert all(word in prompt for word in ["开头字段","文件中段","末尾字段"])
        assert "伪造的资格条件" not in prompt
        return '{"project_name":"长文件"}' if "基本信息" in prompt else ""
    monkeypatch.setattr(base_agent.llm_client, "chat", chat)
    async with private_client(transport=ASGITransport(app=app), base_url="http://test/api") as client:
        upload = await client.post("tenders/upload", files={"file": ("long.txt", source)})
        result = (await client.post("tenders/analyze", json={"tender_id": upload.json()["tender_id"], "local_only": False})).json()
    assert result["mode"] == "mixed"
    assert len(covered) == 2 and "2 段已纳入摘录" in result["source_note"]
    assert result["source_note"] in result["reports"]["files"][0]["content"]


@pytest.mark.anyio
async def test_export_docx_recovers_sample_when_cache_empty(isolated_files):
    from backend.main import _analysis_cache

    _analysis_cache.clear()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api") as client:
        response = await client.post(
            "export/docx",
            json={"task_id": "stale_task_id", "tender_id": "sample_001"},
        )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
