"""Extract positioned native tables and locally recognize scanned tender pages."""

from functools import lru_cache
from io import BytesIO
from threading import Lock
import re

from backend.services.document_loader import DocumentReadError, SourceBlock

_RENDER = Lock()
_OCR = Lock()
_LIMIT = 1000


@lru_cache(maxsize=1)
def _ocr_engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)


def _raster(raw, index):
    import pypdfium2 as pdfium

    with _RENDER:
        pdf = pdfium.PdfDocument(raw)
        try:
            page = pdf[index]
            try:
                scale = min(2.5, 2400 / max(*page.get_size(), 1))
                bitmap = page.render(scale=scale)
                try:
                    return bitmap.to_pil().convert("RGB")
                finally:
                    bitmap.close()
            finally:
                page.close()
        finally:
            pdf.close()


def recognize_image(image, location, native, page_num=None):
    import numpy as np

    if image.convert("L").getextrema()[0] >= 245:
        return [], False
    with _OCR:
        detections, _ = _ocr_engine()(np.array(image))
    compact = lambda s: re.sub(r"\s+", "", s).casefold()
    existing = compact("".join(native))
    blocks = []
    for index, (_, text, confidence) in enumerate(detections or [], 1):
        if text.strip() and compact(text) not in existing:
            blocks.append(
                SourceBlock(
                    location=f"{location} · OCR 第 {index} 行",
                    text=text,
                    page=page_num,
                    method="ocr",
                    confidence=round(float(confidence), 3),
                )
            )
    return blocks, not detections


def _recognized(raw, page_num, native):
    return recognize_image(
        _raster(raw, page_num - 1), f"第 {page_num} 页", native, page_num
    )


def _digital(page, number, plain):
    if not page.lines and not page.rects and not page.curves:
        return [
            SourceBlock(location=f"第 {number} 页 · 第 {i} 行", text=t, page=number)
            for i, t in enumerate(plain.splitlines(), 1)
            if t.strip()
        ]
    tables = [t for t in page.find_tables() if t.rows and len(t.columns) > 1]
    if not tables:
        return [
            SourceBlock(location=f"第 {number} 页 · 第 {i} 行", text=t, page=number)
            for i, t in enumerate(plain.splitlines(), 1)
            if t.strip()
        ]
    positioned = []
    for table_id, table in enumerate(tables, 1):
        grid = [round(column.bbox[0] * 1000 / page.width) for column in table.columns]
        for row_id, (row, values) in enumerate(
            zip(table.rows, table.extract(x_tolerance=2, y_tolerance=3)), 1
        ):
            cells = [(v or "").strip() for v in values]
            if any(cells):
                block = SourceBlock(
                    location=f"第 {number} 页 · 表 {table_id} 第 {row_id} 行",
                    text=" | ".join(cells),
                    cells=cells,
                    page=number,
                    grid=grid,
                    row_in_table=row_id,
                )
                positioned.append((row.bbox[1], row.bbox[0], block))

    def outside_tables(obj):
        if obj["object_type"] != "char":
            return True
        x = (obj["x0"] + obj["x1"]) / 2
        y = (obj["top"] + obj["bottom"]) / 2
        return not any(
            left <= x <= right and top <= y <= bottom
            for left, top, right, bottom in bounds
        )

    bounds = [t.bbox for t in tables]
    for i, line in enumerate(
        page.filter(outside_tables).extract_text_lines(return_chars=False), 1
    ):
        if line["text"].strip():
            positioned.append(
                (
                    line["top"],
                    line["x0"],
                    SourceBlock(
                        location=f"第 {number} 页 · 第 {i} 行",
                        text=line["text"],
                        page=number,
                    ),
                )
            )
    return [item[2] for item in sorted(positioned, key=lambda xy: xy[:2])]


def read_pdf(raw):
    import pdfplumber
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(raw))
    result = []
    if len(reader.pages) > _LIMIT:
        raise DocumentReadError(f"文件超过 {_LIMIT} 页，请按分册上传。")
    with pdfplumber.open(BytesIO(raw)) as layout:
        for index, page in enumerate(layout.pages):
            number = index + 1
            try:
                plain = reader.pages[index].extract_text() or ""
                blocks = _digital(page, number, plain)
                text = "".join(b.text for b in blocks)
                garbled = bool(re.search(r"(?:\(cid:\d+\)){3,}|\ufffd{3,}", text))
                image_area = max(
                    (i["width"] * i["height"] for i in page.images), default=0
                )
                image_page = image_area >= page.width * page.height * 0.18
                if garbled or not text.strip() or image_page:
                    if garbled:
                        blocks = []
                    extra, unreadable = _recognized(
                        raw, number, [b.text for b in blocks]
                    )
                    blocks.extend(extra)
                    if unreadable and (not blocks or image_page):
                        blocks.append(
                            SourceBlock(
                                location=f"第 {number} 页 · 待人工核对",
                                page=number,
                                text="本页包含图像或图形，未能识别其中的文字，请核对原文件。",
                                method="manual",
                            )
                        )
                result.extend(blocks)
            except DocumentReadError:
                raise
            except Exception as exc:
                raise DocumentReadError(
                    f"第 {number} 页解析未完成，请检查该页或另存为可搜索 PDF 后重试。"
                ) from exc
            finally:
                page.close()
    if not any(b.method != "manual" for b in result):
        raise DocumentReadError("未提取到可用正文，请核对原件并重新进行 OCR 识别。")
    return result
