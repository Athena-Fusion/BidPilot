"""Recheck published tender tables and public response material against physical source pages."""

import argparse
import asyncio
import hashlib
from io import BytesIO
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.services.document_loader import DocumentLoader
from backend.services.source_clauses import annotate_source_blocks
from backend.agents.base_agent import AgentContext
from backend.agents.scoring_agent import ScoringAgent
from backend.agents.requirement_agent import RequirementAgent

CASES = {
    "smart-park.pdf": (
        "https://www.ccgp-neimenggu.gov.cn/gpx-bid-file/150202/gpx-tender/2022/8/29/402881dd82e50e610182e857041a251c.pdf?accessCode=c8dd3c0a5b5cb0437b55115899ab8fab",
        "13ba341705e8ecb858eba5de769241cc6616f71e31a04b4662a079e38ce35ad1",
    ),
    "port-tender.zip": (
        "https://ka.sz.gov.cn/attachment/1/1734/1734981/12913107.zip",
        "cecd4aee43916895c7bbe7a442cae35face87fc5d8c0fd46474c8427cd5d9679",
    ),
    "port-response.pdf": (
        "https://ka.sz.gov.cn/attachment/1/1734/1734949/12913107.pdf",
        "862a36286838b5147f4362b1ec22d7349e5097ac8a258be65c7832878849dde3",
    ),
    "full-tender.zip": (
        "https://ka.sz.gov.cn/attachment/1/1605/1605120/12274864.zip",
        "1eb4f5adf79ec187afae0c87564196635ec134ad6dcc0d0816eb240caf8ee4ca",
    ),
    "full-qualification.pdf": (
        "https://ka.sz.gov.cn/attachment/1/1605/1605119/12274864.pdf",
        "14fa3dd7bb9852ff7be49c67947dd327ae4cfde8ee6b5086e2a223f180127f30",
    ),
}


def resource(name, cache):
    dest = cache / name
    url, digest = CASES[name]
    if dest.exists():
        data = dest.read_bytes()
    else:
        with urlopen(url, timeout=120) as response:
            data = response.read(25 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"{name} 的公开版本与核验基准不同，请先重新核对原件。")
    if not dest.exists():
        dest.write_bytes(data)
    return data


def worksheet(name, raw):
    blocks = DocumentLoader.read_blocks(Path(name), raw)
    source = annotate_source_blocks([b.model_dump(exclude_none=True) for b in blocks])
    ctx = AgentContext("public-benchmark", DocumentLoader.analysis_text(blocks))
    ctx.source_blocks = source
    scoring = asyncio.run(ScoringAgent().mock_run(ctx)).output
    requirements = asyncio.run(RequirementAgent().mock_run(ctx)).output
    js = """import fs from 'node:fs';import {compileClauses} from './frontend/src/utils/worksheet.ts';
    const blocks=JSON.parse(fs.readFileSync(0,'utf8'));
    const rows=compileClauses(blocks).map(r=>({name:r.title,score:r.scoring,loc:blocks[r.id].location,extra:r.continuations?.length||0,check:r.check,section:r.section}));
    process.stdout.write(JSON.stringify(rows));"""
    result = subprocess.run(
        ["node", "--input-type=module", "-e", js],
        cwd=ROOT,
        input=json.dumps(source),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout), scoring, requirements


def verify(cache):
    rows, summary, _ = worksheet("园区.pdf", resource("smart-park.pdf", cache))
    coords = (
        [(19, 2, i) for i in range(3, 7)]
        + [(20, 1, i) for i in range(2, 11)]
        + [(21, 1, 1)]
    )
    scores = [12, 8, 5, 10, 5, 5, 5, 10, 15, 3, 2, 5, 5, 10]
    by_loc = {r["loc"]: r for r in rows}
    for (page, table, row), score in zip(coords, scores):
        result = by_loc[f"第 {page} 页 · 表 {table} 第 {row} 行"]
        assert float(result["score"].split(" 分 · ")[0]) == score
    assert sum(scores) == 100
    assert [r["score"] for r in summary["items"]] == scores
    print("内蒙古智慧园区：第 19–21 页 14 项分值和原文位置全部通过，满分合计 100。")
    with ZipFile(BytesIO(resource("port-tender.zip", cache))) as bundle:
        observed = []
        for suffix in [".pdf", ".docx"]:
            member = next(
                n
                for n in bundle.namelist()
                if not n.startswith("__MACOSX") and n.lower().endswith(suffix)
            )
            rows, summary, _ = worksheet("智慧口岸" + suffix, bundle.read(member))
            assert [r["score"] for r in summary["items"]] == [
                15,
                8,
                8,
                3,
                3,
                8,
                10,
                20,
                10,
                5,
            ]
            selected = [
                r
                for r in rows
                if "% 权重" in r["score"]
                and (
                    r["loc"].startswith("表 6 第 ")
                    if suffix == ".docx"
                    else any(
                        r["loc"].startswith(f"第 {p} 页 · 表 ") for p in range(5, 10)
                    )
                )
            ]
            values = [int(r["score"].split("%")[0]) for r in selected]
            assert values == [10, 55, 15, 8, 8, 3, 3, 8, 10, 30, 20, 10, 5, 5]
            if suffix == ".pdf":
                assert sum(r["extra"] for r in selected) == 3
            observed.append(["".join(r["name"].split()) for r in selected])
        assert observed[0] == observed[1]
    print(
        "深圳智慧口岸：PDF 与 DOCX 的 4 项分类、10 项细则权重和名称一致，PDF 三处跨页续表均保留。"
    )
    evidence = DocumentLoader.read_blocks(
        Path("公开声明函.pdf"), resource("port-response.pdf", cache)
    )
    assert {b.page for b in evidence} == {1, 2, 3}
    assert any(b.page == 1 and "中小企业声明函" in b.text for b in evidence)
    assert any(b.method == "ocr" for b in evidence)
    print(
        "同项目公开响应材料：三页可追溯，声明函标题位于第一页，含图像页完成本地 OCR。"
    )
    with ZipFile(BytesIO(resource("full-tender.zip", cache))) as bundle:
        name = next(
            n
            for n in bundle.namelist()
            if n.lower().endswith(".pdf") and not n.startswith("__MACOSX")
        )
        rows, summary, qualifications = worksheet("2025口岸政务.pdf", bundle.read(name))
    assert [r["score"] for r in summary["items"]] == [
        7,
        6,
        5,
        4,
        1,
        12,
        20,
        5,
        4,
        12,
        8,
        1,
        5,
    ]
    assert (
        summary["score_breakdown"] == "价格10% + 技术部分60% + 商务部分25% + 诚信情况5%"
    )
    checks = [
        r
        for r in rows
        if r["section"] == "资格要求" and r.get("check") == "qualification"
    ]
    official = DocumentLoader.read_blocks(
        Path("资格性审查表.pdf"), resource("full-qualification.pdf", cache)
    )
    listed = [
        b.cells[0] for b in official if b.cells and re.match(r"^\d+\.", b.cells[0])
    ]
    assert len(checks) == len(listed) == 9
    assert [r["name"] for r in checks] == [r["requirement"] for r in qualifications]

    def wording(s):
        return re.sub(r'[\s，,。；;：:“”"（）()、.]', "", re.sub(r"^\d+\.", "", s))

    for i, (check, line) in enumerate(zip(checks, listed)):
        expected = wording(line)
        # The published qualification checklist stops mid-sentence in its first item.
        if i == 0:
            expected += "投标如出现上述情形该两家或以上供应商的投标文件均按无效投标处理"
        assert wording(check["name"]) == expected, (i + 1, check["loc"])
    conformity = [r for r in rows if r.get("check") == "conformity"]
    by_location = {r["loc"]: r for r in rows}
    for location, required, excluded in [
        ("第 33 页 · 第 8 行", ("10分钟", "30分钟", "4小时"), "故障恢复时间"),
        ("第 34 页 · 第 10 行", ("日常运维记录", "整改方案"), "其他要求"),
        ("第 43 页 · 第 14 行", ("2026年6月30日", "三十六个月"), "付款方式"),
        ("第 44 页 · 第 2 行", ("（1）管理台账", "（4）服务期结束工作报告"), "演示要求"),
    ]:
        row = by_location[location]
        title = "".join(row["name"].split())
        assert row["extra"] > 0 and all(word in title for word in required), location
        assert excluded not in title, location
    assert [r["loc"] for r in conformity] == [
        f"第 4 页 · 表 2 第 {i} 行" for i in range(2, 15)
    ]
    print(
        "深圳口岸政务：资格要求 9 项逐项对照官方审查表，招标文件中的完整资格限制已保留；符合性审查表 13 行均可定位。"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", type=Path, help="可复用的公开原件下载缓存")
    args = parser.parse_args()
    if args.cache:
        args.cache.mkdir(parents=True, exist_ok=True)
        verify(args.cache)
    else:
        with tempfile.TemporaryDirectory() as directory:
            verify(Path(directory))
