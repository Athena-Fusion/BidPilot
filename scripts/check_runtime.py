"""Exercise a disposable private workspace inside the release candidate container."""

import argparse
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import time
from uuid import uuid4

import httpx
from PIL import Image, ImageDraw, ImageFont


def check(base_url):
    from backend.services import workspace

    user = "发布验证-" + uuid4().hex
    key = workspace.provision(user)
    scan = Image.new("RGB", (1100, 230), "white")
    ImageDraw.Draw(scan).text(
        (35, 65),
        "PROJECT EVIDENCE 47",
        fill="black",
        font=ImageFont.load_default(size=52),
    )
    payload = BytesIO()
    scan.save(payload, format="PDF")
    with httpx.Client(
        base_url=base_url, headers={"Authorization": "Bearer " + key}, timeout=30
    ) as client:
        upload = (
            client.post(
                "tenders/upload", files={"file": ("evidence.pdf", payload.getvalue())}
            )
            .raise_for_status()
            .json()
        )
        request = {"tender_id": upload["tender_id"]}
        job = (
            client.post(
                "tenders/analyze", headers={"Prefer": "respond-async"}, json=request
            )
            .raise_for_status()
            .json()["job"]
        )
        end = time.monotonic() + 90
        while time.monotonic() < end:
            state = client.get("tenders/analysis-jobs/" + job).raise_for_status().json()
            if state["state"] == "failed":
                raise RuntimeError(state["message"])
            if state["state"] == "done":
                break
            time.sleep(0.3)
        else:
            raise TimeoutError("后台分析未在 90 秒内完成。")
        assert (
            client.get("tenders/analyses/" + state["result_id"])
            .raise_for_status()
            .json()["source_file_name"]
            == "evidence.pdf"
        )
        url = "worksheets/" + str(uuid4())
        project = (
            client.put(url, json={**request, "title": "镜像验收"})
            .raise_for_status()
            .json()
        )
        text = "".join(
            b["text"] for b in project["blocks"] if b.get("method") == "ocr"
        ).replace(" ", "")
        assert "EVIDENCE47" in text.upper() and project["role"] == "owner"
        assert (
            client.get(url + "/original").raise_for_status().content
            == payload.getvalue()
        )
        assert httpx.get(base_url + url + "/original").status_code == 401
        bid = "验收佐证第 47 项。".encode()
        client.post(
            url + "/documents",
            data={"base_revision": 0},
            files={"file": ("验收佐证.txt", bid)},
        ).raise_for_status()
        saved = (
            client.put(
                url + "/rows/0",
                json={
                    "status": "已核验",
                    "owner": user,
                    "note": "已核对原件",
                    "evidence": [{"revision": 1, "block": 0}],
                },
            )
            .raise_for_status()
            .json()
        )
    print("具名工作区、扫描 PDF、后台分析、原件下载和匿名访问限制通过。")
    return {
        "key": key,
        "user": user,
        "url": url,
        "result": state["result_id"],
        "review": saved,
        "source_digest": hashlib.sha256(payload.getvalue()).hexdigest(),
        "bid_digest": hashlib.sha256(bid).hexdigest(),
    }


def reopen(base_url, state):
    with httpx.Client(
        base_url=base_url, headers={"Authorization": "Bearer " + state["key"]}
    ) as c:
        path = state["url"]
        res = c.get(path).raise_for_status()
        assert res.headers["Cache-Control"] == "private, no-store"
        sheet = res.json()
        assert sheet["role"] == "owner" and sheet["reviews"]["0"] == state["review"]
        assert c.get("workspace/me").raise_for_status().json()["name"] == state["user"]
        for url, expected in [
            (path + "/original", state["source_digest"]),
            (path + "/documents/1/original", state["bid_digest"]),
        ]:
            assert (
                hashlib.sha256(c.get(url).raise_for_status().content).hexdigest()
                == expected
            )
        assert (
            c.get("tenders/analyses/" + state["result"])
            .raise_for_status()
            .json()["source_file_name"]
            == "evidence.pdf"
        )
        assert any(
            e["actor"] == state["user"] and e["action"] == "保存核验"
            for e in c.get(path + "/audit").raise_for_status().json()
        )
    print("已有凭据、项目权限、原件、成稿、核验意见、操作记录和分析历史全部恢复。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:7860/api/")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--save-state", type=Path, help="将临时验收凭据与预期值保存到一个新文件。"
    )
    group.add_argument(
        "--reopen", type=Path, help="用之前的验收记录检查容器重建后的数据。"
    )
    args = parser.parse_args()
    base = args.base.rstrip("/") + "/"
    if args.reopen:
        reopen(base, json.loads(args.reopen.read_text()))
    else:
        state = check(base)
        if args.save_state:
            with os.fdopen(
                os.open(args.save_state, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600),
                "w",
            ) as stream:
                json.dump(state, stream)
