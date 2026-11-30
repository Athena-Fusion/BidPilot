from pathlib import Path
from uuid import uuid4

import pytest
from docx import Document
from httpx import ASGITransport
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from backend import main
from backend.services.document_loader import DocumentLoader


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_saved_source_and_concurrent_review(
    tmp_path, monkeypatch, private_client
):
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr("backend.services.project_store.OUTPUT_DIR", tmp_path)
    original = "项目名称：测试\n\n须提交合同。\n须提交合同。".encode()
    async with private_client(
        transport=ASGITransport(app=main.app), base_url="http://test/api/"
    ) as client:
        upload = await client.post(
            "tenders/upload", files={"file": ("测试.txt", original)}
        )
        tender = upload.json()["tender_id"]
        url = "worksheets/" + str(uuid4())
        request = {"tender_id": tender, "title": "测试", "filename": "测试.txt"}
        initial = (await client.put(url, json=request)).json()
        assert [block["location"] for block in initial["blocks"]] == [
            "第 1 行",
            "第 3 行",
            "第 4 行",
        ]
        assert initial["blocks"][1]["text"] == initial["blocks"][2]["text"]
        first = {
            "owner": "李工",
            "status": "需补材料",
            "note": "缺签章",
            "materials": "合同签章页",
            "version": 0,
        }
        saved = await client.put(url + "/rows/1", json=first)
        assert saved.json()["version"] == 1
        assert (await client.put(url + "/rows/1", json=first)).json() == saved.json()
        assert (
            await client.put(url + "/rows/1", json={**first, "owner": "王工"})
        ).status_code == 409
        assert (
            await client.put(url + "/rows/2", json={**first, "owner": "王工"})
        ).status_code == 200
        assert (await client.put(url + "/rows/100", json=first)).status_code == 404
        assert (
            await client.put(url + "/rows/2", json={**first, "status": "??"})
        ).status_code == 422
        assert (await client.put(url, json=request)).json()["reviews"][
            "1"
        ] == saved.json()
        assert (
            await client.put(url, json={**request, "tender_id": "sample_001"})
        ).status_code == 409
        (tmp_path / (tender + ".txt")).unlink()
        assert (await client.put(url, json=request)).json()["reviews"][
            "1"
        ] == saved.json()
        assert (await client.get(url + "/original")).content == original
        state = (await client.get(url)).json()
        assert state["reviews"]["1"]["note"] == "缺签章"
        assert state["reviews"]["2"]["owner"] == "王工"


def test_docx_table_and_paragraph_locations(tmp_path: Path):
    doc = Document()
    doc.add_paragraph("投标文件")
    doc.add_paragraph("")
    table = doc.add_table(rows=2, cols=2)
    for row, fields in zip(table.rows, [("评分项", "分值"), ("交付计划", "8")]):
        for cell, value in zip(row.cells, fields):
            cell.text = value
    doc.add_paragraph("须提交验收证明")
    path = tmp_path / "tender.docx"
    doc.save(path)
    blocks = DocumentLoader.read_blocks(path)
    assert [b.location for b in blocks] == [
        "正文第 1 段",
        "表 1 第 1 行",
        "表 1 第 2 行",
        "正文第 3 段",
    ]
    assert blocks[2].cells == ["交付计划", "8"]


def test_pdf_physical_page_locations(tmp_path: Path):
    writer = PdfWriter()
    writer.add_blank_page(width=600, height=800)
    page = writer.add_blank_page(width=600, height=800)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    stream = DecodedStreamObject()
    stream.set_data(b"BT /F1 12 Tf 40 700 Td (Second page requirement) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(stream)
    path = tmp_path / "tender.pdf"
    writer.write(path)
    blocks = DocumentLoader.read_blocks(path)
    assert [(b.page, b.location, b.text) for b in blocks] == [
        (2, "第 2 页 · 第 1 行", "Second page requirement")
    ]
