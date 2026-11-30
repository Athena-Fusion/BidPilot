from io import BytesIO
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image, ImageDraw, ImageFont
from pypdf import PdfWriter

from backend import main
from backend.services import workspace
from backend.services.document_loader import DocumentLoader


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_private_project_evidence_versions_and_permissions(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)
    creds = {
        name: {"Authorization": "Bearer " + workspace.provision(name)}
        for name in ["宋工", "审核人", "同事"]
    }
    owner, reviewer, outsider = creds.values()
    tid_text = "项目名称：采购项目\n须提交验收证明。"
    async with AsyncClient(
        transport=ASGITransport(app=main.app), base_url="http://test/api"
    ) as c:
        upload = {"file": ("需求.txt", tid_text.encode())}
        assert (await c.post("tenders/upload", files=upload)).status_code == 401
        tender = (await c.post("tenders/upload", headers=owner, files=upload)).json()[
            "tender_id"
        ]
        result = (
            await c.post("tenders/analyze", headers=owner, json={"tender_id": tender})
        ).json()
        assert (await c.get("tenders/analyses", headers=owner)).json()[0][
            "id"
        ] == result["task_id"]
        assert (
            await c.get("tenders/analyses/" + result["task_id"], headers=outsider)
        ).status_code == 404
        main._analysis_cache.clear()
        restored = (
            await c.get("tenders/analyses/" + result["task_id"], headers=owner)
        ).json()
        assert restored == result and restored["source_file_name"] == "需求.txt"
        for path, body in [
            ("tenders/analyze", {"tender_id": tender}),
            ("bid/solution", {"task_id": result["task_id"]}),
            ("export/markdown", {"task_id": result["task_id"]}),
        ]:
            assert (await c.post(path, headers=outsider, json=body)).status_code == 404
        key = str(uuid4())
        url = "worksheets/" + key
        create = {"tender_id": tender, "title": "项目甲"}
        assert (await c.put(url, headers=outsider, json=create)).status_code == 404
        assert (await c.put(url, headers=owner, json=create)).json()["role"] == "owner"
        assert (await c.get(url + "/original")).status_code == 401
        assert (await c.get(url + "/original", headers=outsider)).status_code == 403
        assert (await c.get("worksheets", headers=outsider)).json() == []
        assert (
            await c.put(
                url + "/members",
                headers=owner,
                json={"name": "审核人", "role": "viewer"},
            )
        ).status_code == 200
        assert (await c.get("worksheets", headers=reviewer)).json()[0]["id"] == key
        assert (
            await c.get(url + "/original", headers=reviewer)
        ).content == tid_text.encode()
        row = url + "/rows/1"
        assert (
            await c.put(row, headers=reviewer, json={"owner": "审核人"})
        ).status_code == 403
        assert (
            await c.put(
                url + "/members",
                headers=reviewer,
                json={"name": "审核人", "role": "editor"},
            )
        ).status_code == 403
        assert (
            await c.put(
                url + "/members",
                headers=owner,
                json={"name": "审核人", "role": "editor"},
            )
        ).status_code == 200
        yes = {"status": "已核验", "owner": "审核人"}
        assert (await c.put(row, headers=reviewer, json=yes)).status_code == 422
        raw = "验收报告签字页\n合同首页".encode()
        doc = {"file": ("证据.txt", raw)}
        for _ in range(2):
            assert (
                await c.post(
                    url + "/documents",
                    data={"base_revision": 0},
                    files=doc,
                    headers=reviewer,
                )
            ).json()["revision"] == 1
        assert (
            await c.get(url + "/documents/1/original", headers=reviewer)
        ).content == raw
        assert (await c.get(url + "/documents/1", headers=reviewer)).json()["blocks"][
            1
        ]["text"] == "合同首页"
        invalid = {**yes, "evidence": [{"revision": 1, "block": 2}]}
        assert (await c.put(row, headers=reviewer, json=invalid)).status_code == 422
        valid = {
            **yes,
            "evidence": [{"revision": 1, "block": 0}, {"revision": 1, "block": 1}],
        }
        saved = (await c.put(row, headers=reviewer, json=valid)).json()
        assert saved["version"] == 1
        next_file = {"file": ("新版.txt", "最新签章".encode())}
        assert (
            await c.post(
                url + "/documents",
                data={"base_revision": 0},
                files=next_file,
                headers=owner,
            )
        ).status_code == 409
        await c.post(
            url + "/documents",
            data={"base_revision": 1},
            files=next_file,
            headers=owner,
        )
        changed = (await c.get(url, headers=owner)).json()["reviews"]["1"]
        assert (
            changed["status"] == "核验中" and changed["evidence"] == valid["evidence"]
        )
        assert (
            await c.put(row, headers=owner, json={**changed, "status": "已核验"})
        ).status_code == 422
        current = {
            **changed,
            "status": "已核验",
            "evidence": [{"revision": 2, "block": 0}],
        }
        assert (await c.put(row, headers=owner, json=current)).status_code == 200
        supplement = {"file": ("更正.txt", "供应商应提交最新版盖章页".encode())}
        for _ in range(2):
            assert (
                await c.post(
                    url + "/supplements",
                    headers=reviewer,
                    files=supplement,
                    data={"base_revision": 0},
                )
            ).json()["revision"] == 1
        snap = (await c.get(url, headers=reviewer)).json()
        assert snap["blocks"][2]["location"] == "补遗 1 · 第 1 行"
        assert snap["reviews"]["1"]["status"] == "核验中"
        new = {
            **snap["reviews"]["1"],
            "status": "已核验",
            "evidence": [],
            "superseded_by": 2,
        }
        assert (await c.put(row, headers=reviewer, json=new)).status_code == 412
        assert (
            await c.put(row, headers=reviewer, json={**new, "source_revision": 1})
        ).status_code == 200
        assert (
            await c.put(
                row,
                headers=reviewer,
                json={
                    **new,
                    "source_revision": 1,
                    "version": new["version"] + 1,
                    "superseded_by": 0,
                },
            )
        ).status_code == 422
        assert (
            await c.get(url + "/supplements/1/original", headers=owner)
        ).content == supplement["file"][1]
        history = (await c.get(url + "/audit", headers=reviewer)).json()
        assert {e["actor"] for e in history} == {"宋工", "审核人"}
        assert {"保存核验", "追加招标补遗", "成稿换版待复核", "新增补遗待复核"} <= {
            e["action"] for e in history
        }
        assert (
            await c.delete(url + "/members/审核人", headers=owner)
        ).status_code == 200
        for path in [
            url,
            url + "/audit",
            url + "/original",
            url + "/documents/1/original",
            url + "/supplements/1/original",
        ]:
            assert (await c.get(path, headers=reviewer)).status_code == 403
        workspace.provision("宋工", rotate=True)
        assert (await c.get(url, headers=owner)).status_code == 401


def test_scanned_page_survives_between_native_pages(tmp_path):
    def scan(text):
        image = Image.new("RGB", (1150, 270), "white")
        ImageDraw.Draw(image).text(
            (40, 70), text, fill="black", font=ImageFont.load_default(size=54)
        )
        out = BytesIO()
        image.save(out, format="PDF", resolution=150)
        return BytesIO(out.getvalue())

    pdf = PdfWriter()
    pdf.add_blank_page(width=600, height=800)
    pdf.append(scan("PROJECT EVIDENCE 47"))
    pdf.add_blank_page(width=600, height=800)
    path = tmp_path / "mixed.pdf"
    pdf.write(path)
    blocks = DocumentLoader.read_blocks(path)
    assert all(b.page == 2 and b.method == "ocr" for b in blocks)
    assert "EVIDENCE47" in "".join(b.text for b in blocks).upper().replace(" ", "")


def test_online_backup_restore_keeps_privacy_and_source(tmp_path, monkeypatch):
    from backend.services import worksheet_service as sheets
    from backend.services import project_backup
    from backend.services.document_loader import SourceBlock

    output = tmp_path / "live" / "outputs"
    output.mkdir(parents=True)
    monkeypatch.setattr("backend.services.project_store.OUTPUT_DIR", output)
    key = workspace.provision("归档员")
    source = "原始内容".encode()
    tid = "upload_" + "a" * 32
    uploads = output.parent / "uploads"
    uploads.mkdir()
    (uploads / (tid + ".txt")).write_bytes(source)
    with sheets.connection() as db:
        db.execute("INSERT INTO uploads VALUES (?,?)", (tid, "归档员"))
    sheets.create(
        "project",
        tid,
        "归档",
        "投标.txt",
        [SourceBlock(location="第 1 行", text="原始内容")],
        source,
        "归档员",
    )
    archive = tmp_path / "archive.zip"
    project_backup.backup(output, archive)
    with pytest.raises(FileExistsError):
        project_backup.backup(output, archive)
    target = tmp_path / "restored"
    project_backup.restore(archive, target)
    with pytest.raises(ValueError):
        project_backup.restore(archive, target)
    monkeypatch.setattr("backend.services.project_store.OUTPUT_DIR", target / "outputs")
    assert workspace.identity("Bearer " + key) == "归档员"
    assert sheets.read("project", "归档员")["role"] == "owner"
    assert sheets.source_file("project", "归档员")[1] == source
    assert (target / "uploads" / (tid + ".txt")).read_bytes() == source
    with sheets.connection() as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_word_nested_table_and_scanned_evidence(tmp_path):
    from docx import Document

    doc = Document()
    cell = doc.add_table(rows=1, cols=1).cell(0, 0)
    cell.add_table(rows=1, cols=1).cell(0, 0).text = "须提交报告与发票"
    im = Image.new("RGB", (1100, 230), "white")
    ImageDraw.Draw(im).text(
        (40, 65),
        "PROJECT CERTIFICATE 72",
        fill="black",
        font=ImageFont.load_default(size=52),
    )
    data = BytesIO()
    im.save(data, format="PNG")
    data.seek(0)
    doc.add_picture(data)
    doc.sections[0].footer.paragraphs[0].text = "页脚补充材料"
    path = tmp_path / "佐证.docx"
    doc.save(path)
    blocks = DocumentLoader.read_blocks(path)
    assert any("内表" in b.location and "发票" in b.text for b in blocks)
    assert any(b.method == "ocr" and "CERTIFICATE" in b.text for b in blocks)
    assert any(
        b.location.startswith("页脚") and b.text == "页脚补充材料" for b in blocks
    )


@pytest.mark.anyio
async def test_async_import_recovers_and_rechecks_revocation(tmp_path):
    from backend.services import import_queue, project_store

    key = workspace.provision("导入员")
    auth = {"Authorization": "Bearer " + key}
    async_auth = {**auth, "Prefer": "respond-async"}
    async with AsyncClient(
        transport=ASGITransport(app=main.app), base_url="http://test/api"
    ) as c:
        project = str(uuid4())
        url = "worksheets/" + project
        await c.put(
            url, headers=auth, json={"tender_id": "sample_001", "title": "异步导入"}
        )
        files = [
            ("file", ("合同.txt", "合同原件".encode())),
            ("file", ("验收.txt", "验收原件".encode())),
        ]

        async def enqueue():
            return await c.post(
                url + "/documents",
                headers=async_auth,
                data={"base_revision": 0},
                files=files,
            )

        response = await enqueue()
        assert response.status_code == 202
        assert (await enqueue()).json() == response.json()
        # Model the persisted state after a previous worker lost its OS lock on shutdown.
        with project_store.connection() as db:
            db.execute(
                "UPDATE imports SET state='running' WHERE id=?",
                (response.json()["job"],),
            )
        assert import_queue.one()
        assert not import_queue.one()
        assert (await c.get(url + "/imports", headers=auth)).json()[0][
            "state"
        ] == "done"
        assert (
            await c.get(url + "/documents/1/volumes/2/original", headers=auth)
        ).content == "验收原件".encode()
        assert (await c.get(url + "/documents/1/volumes/2/original")).status_code == 401
        state = (await c.get(url, headers=auth)).json()
        assert len(state["documents"]) == 1 and state["imports"][0]["progress"] == 2
        bad = await c.post(
            url + "/supplements",
            headers=async_auth,
            data={"base_revision": 0},
            files={"file": ("坏.pdf", b"invalid")},
        )
        assert bad.status_code == 202 and import_queue.one()
        assert (await c.get(url + "/imports", headers=auth)).json()[0][
            "state"
        ] == "failed"
        assert (await c.get(url, headers=auth)).json()["supplements"] == []
        pending = await c.post(
            url + "/supplements",
            headers=async_auth,
            data={"base_revision": 0},
            files={"file": ("更正.txt", "更正内容".encode())},
        )
        with project_store.connection() as db:
            db.execute("UPDATE accounts SET digest=NULL WHERE name='导入员'")
        assert import_queue.one()
        with project_store.connection() as db:
            assert (
                db.execute(
                    "SELECT state FROM imports WHERE id=?", (pending.json()["job"],)
                ).fetchone()[0]
                == "failed"
            )
            assert db.execute("SELECT count(*) FROM import_files").fetchone()[0] == 0


@pytest.mark.anyio
async def test_private_analysis_job_reopens_after_restart(tmp_path, monkeypatch):
    import asyncio
    from backend.services import analysis_jobs, project_store

    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)
    member = {"Authorization": "Bearer " + workspace.provision("项目组员")}
    other = {"Authorization": "Bearer " + workspace.provision("其他组员")}
    async with AsyncClient(
        transport=ASGITransport(app=main.app), base_url="http://test/api/"
    ) as c:
        upload = await c.post(
            "tenders/upload",
            headers=member,
            files={
                "file": (
                    "资格要求.txt",
                    "项目名称：城市采购\n须提供营业执照。".encode(),
                )
            },
        )
        params = {"tender_id": upload.json()["tender_id"]}

        async def enqueue():
            return await c.post(
                "tenders/analyze",
                headers={**member, "Prefer": "respond-async"},
                json=params,
            )

        response = await enqueue()
        assert (
            response.status_code == 202 and (await enqueue()).json() == response.json()
        )
        job = response.json()["job"]
        path = "tenders/analysis-jobs/" + job
        assert (await c.get(path, headers=other)).status_code == 404
        with project_store.connection() as db:
            db.execute("UPDATE analysis_jobs SET state='running' WHERE id=?", (job,))
        assert await asyncio.to_thread(analysis_jobs.one)
        assert not await asyncio.to_thread(analysis_jobs.one)
        state = (await c.get(path, headers=member)).json()
        assert state["state"] == "done" and state["filename"] == "资格要求.txt"
        result = await c.get("tenders/analyses/" + state["result_id"], headers=member)
        assert result.json()["tender_id"] == params["tender_id"]
        revoked = (await enqueue()).json()["job"]
        with project_store.connection() as db:
            db.execute("UPDATE accounts SET digest=NULL WHERE name='项目组员'")
        assert await asyncio.to_thread(analysis_jobs.one)
        with project_store.connection() as db:
            assert (
                db.execute(
                    "SELECT state FROM analysis_jobs WHERE id=?", (revoked,)
                ).fetchone()[0]
                == "failed"
            )
            assert (
                db.execute("SELECT COUNT(*) FROM analysis_results").fetchone()[0] == 1
            )


@pytest.mark.anyio
async def test_report_and_worksheet_only_use_the_named_scoring_table(
    tmp_path, monkeypatch
):
    from docx import Document

    doc = Document()
    doc.add_paragraph("项目名称：接口验收项目")
    doc.add_paragraph("申请人的资格要求：")
    doc.add_paragraph("1.须提供营业执照。")
    doc.add_paragraph("2.具备独立法人资格。")
    doc.add_paragraph("注：请核对资格原文。")
    data = [
        [
            ["序号", "评分项", "权重(%)", "评分准则"],
            ["1", "合同业绩", "12", "须提供合同"],
        ],
        [["系统名称", "数量", "设备型号"], ["运行系统", "62", "设备甲"]],
    ]
    for values in data:
        table = doc.add_table(rows=0, cols=len(values[0]))
        for values_row in values:
            for cell, value in zip(table.add_row().cells, values_row):
                cell.text = value
    buf = BytesIO()
    doc.save(buf)
    member = {"Authorization": "Bearer " + workspace.provision("验收员")}
    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)
    async with AsyncClient(
        transport=ASGITransport(app=main.app), base_url="http://test/api/"
    ) as c:
        uploaded = await c.post(
            "tenders/upload",
            headers=member,
            files={"file": ("采购.docx", buf.getvalue())},
        )
        tender = uploaded.json()["tender_id"]
        result = (
            await c.post("tenders/analyze", headers=member, json={"tender_id": tender})
        ).json()
        assert [r["requirement"] for r in result["requirements"]] == [
            "须提供营业执照。",
            "具备独立法人资格。",
        ]
        [item] = result["scoring"]["items"]
        assert (item["score"], item["unit"], item["location"]) == (
            12,
            "%",
            "表 1 第 2 行",
        )
        assert "合同业绩（12%）" in result["reports"]["files"][0]["content"]
        sheet = (
            await c.put(
                "worksheets/" + str(uuid4()),
                headers=member,
                json={"tender_id": tender, "title": "核验"},
            )
        ).json()
        [source] = [b["scored"] for b in sheet["blocks"] if b.get("scored")]
        assert (source["item"], source["location"]) == (item["item"], item["location"])


@pytest.mark.anyio
async def test_private_model_http_contract():
    import json
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    from backend.agents.base_agent import LLMClient

    seen = []

    class Endpoint(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append((self.path, self.headers.get("Authorization"), body))
            answer = (
                {"response": "本地接口回执"}
                if self.path == "/generate"
                else {"choices": [{"message": {"content": "兼容接口回执"}}]}
            )
            data = json.dumps(answer).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    with ThreadingHTTPServer(("127.0.0.1", 0), Endpoint) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            root = f"http://127.0.0.1:{server.server_port}"
            client = LLMClient()
            client.mock_mode = False
            client.custom_mode = True
            client.openai_mode = False
            client.base_url = root + "/generate"
            client.model = "私有测试模型"
            client.api_key = ""
            assert await client.chat("问题", "规则") == "本地接口回执"
            client.api_key = "test-only"
            client.openai_mode = True
            client.base_url = root + "/v1/"
            assert await client.chat("问题", "规则") == "兼容接口回执"
            assert await client.chat_json("JSON 问题", "规则") == "兼容接口回执"
        finally:
            server.shutdown()
            thread.join()
    assert seen[0] == (
        "/generate",
        None,
        {"model": "私有测试模型", "system": "规则", "prompt": "问题", "stream": False},
    )
    assert seen[1][0:2] == ("/v1/chat/completions", "Bearer test-only")
    assert "response_format" not in seen[1][2]
    assert seen[2][2]["response_format"] == {"type": "json_object"}


@pytest.mark.anyio
async def test_private_word_export_is_editable(tmp_path, monkeypatch):
    from io import BytesIO
    from docx import Document

    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)
    headers = {"Authorization": "Bearer " + workspace.provision("文档验收员")}
    async with AsyncClient(
        transport=ASGITransport(app=main.app), base_url="http://test/api/"
    ) as client:
        upload = await client.post(
            "tenders/upload",
            headers=headers,
            files={
                "file": (
                    "采购.txt",
                    "项目名称：可编辑工作稿\n采购人：验收单位\n★须提交 A|B 合同关键页。".encode(),
                )
            },
        )
        result = await client.post(
            "tenders/analyze",
            headers=headers,
            json={"tender_id": upload.json()["tender_id"]},
        )
        assert result.status_code == 200
        response = await client.post(
            "export/docx", headers=headers, json={"task_id": result.json()["task_id"]}
        )
        assert response.status_code == 200
        assert response.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        )
        outsider = {"Authorization": "Bearer " + workspace.provision("其他文档成员")}
        for unauthorized in ({}, outsider):
            denied = await client.post(
                "export/docx",
                headers=unauthorized,
                json={"task_id": result.json()["task_id"]},
            )
            assert denied.status_code in (401, 404)
        assert response.headers["cache-control"] == "private, no-store"
        document = Document(BytesIO(response.content))
        text = "\n".join(paragraph.text for paragraph in document.paragraphs)
        assert "投标工作稿" in text and "可编辑工作稿" in text
        assert any(
            "A|B" in row.cells[1].text
            for table in document.tables
            for row in table.rows[1:]
        )
        assert "需人工确认" in text


@pytest.mark.anyio
async def test_private_processing_choice_survives_restart(tmp_path, monkeypatch):
    import asyncio
    from backend.agents import base_agent
    from backend.services import analysis_jobs, project_store

    calls = []

    async def model(prompt, system):
        calls.append(system)
        return ""

    monkeypatch.setattr(main, "UPLOAD_DIR", tmp_path)
    monkeypatch.setattr(main, "MOCK_MODE", False)
    monkeypatch.setattr(base_agent, "MOCK_MODE", False)
    monkeypatch.setattr("backend.services.tender_service.MOCK_MODE", False)
    monkeypatch.setattr(base_agent.llm_client, "chat", model)
    monkeypatch.setattr(base_agent.llm_client, "chat_json", model)
    headers = {"Authorization": "Bearer " + workspace.provision("本地处理员")}
    async with AsyncClient(
        transport=ASGITransport(app=main.app),
        base_url="http://test/api/",
        headers=headers,
    ) as c:
        raw = "项目名称：资格验收\n" + "采购原文。" * 2900

        async def upload():
            response = await c.post(
                "tenders/upload", files={"file": ("招标文件.txt", raw.encode())}
            )
            return response.raise_for_status().json()["tender_id"]

        tender = await upload()

        async def enqueue(**flags):
            response = await c.post(
                "tenders/analyze",
                headers={"Prefer": "respond-async"},
                json={"tender_id": tender, **flags},
            )
            return response.raise_for_status().json()["job"]

        local = await enqueue()
        assert await enqueue(local_only=True) == local
        remote = await enqueue(local_only=False)
        assert remote != local
        with project_store.connection() as db:
            db.execute("UPDATE analysis_jobs SET state='running' WHERE id=?", (local,))
        assert await asyncio.to_thread(analysis_jobs.one)
        a = (await c.get("tenders/analysis-jobs/" + local)).raise_for_status().json()
        assert a["state"] == "done"
        result = (
            (await c.get("tenders/analyses/" + a["result_id"]))
            .raise_for_status()
            .json()
        )
        assert result["mode"] == "mock" and "工作区内" in result["source_note"]
        for kind in ("solution", "response-table", "compliance-check"):
            (
                await c.post(
                    "bid/" + kind, json={"tender_id": tender, "task_id": "lost"}
                )
            ).raise_for_status()
        assert len((await c.get("tenders/analyses")).json()) == 1
        (
            await c.post("bid/solution", json={"tender_id": await upload()})
        ).raise_for_status()
        assert not calls
        assert await asyncio.to_thread(analysis_jobs.one)
        b = (await c.get("tenders/analysis-jobs/" + remote)).raise_for_status().json()
        assert b["state"] == "done" and b["result_id"] != a["result_id"]
        assert any("摘录助手" in system for system in calls) and len(calls) > 2
