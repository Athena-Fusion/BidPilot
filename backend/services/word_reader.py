"""Read Word body, nested tables, text boxes, images and referenced notes."""

from io import BytesIO
from zipfile import ZipFile

from docx import Document
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from lxml import etree
from PIL import Image, UnidentifiedImageError

from backend.services.document_loader import DocumentReadError, SourceBlock
from backend.services.pdf_reader import recognize_image


def read_word(raw):
    with ZipFile(BytesIO(raw)) as archive:
        if sum(info.file_size for info in archive.infolist()) > 160 * 1024 * 1024:
            raise DocumentReadError("Word 文档解压后过大，请按分册上传。")
    doc = Document(BytesIO(raw))
    blocks = []
    image_cache = {}

    def graphics(paragraph, location):
        for i, box in enumerate(paragraph._p.xpath(".//w:txbxContent"), 1):
            text = (
                "".join(box.itertext())
                if not box.findall(".//" + qn("w:t"))
                else "".join(t.text or "" for t in box.findall(".//" + qn("w:t")))
            )
            if text.strip():
                blocks.append(
                    SourceBlock(location=f"{location} · 文本框 {i}", text=text)
                )
        for i, blip in enumerate(paragraph._p.xpath(".//a:blip"), 1):
            pos = f"{location} · 图片 {i}"
            key = blip.get(qn("r:embed"))
            part = paragraph.part.related_parts.get(key)
            if part is None:
                blocks.append(
                    SourceBlock(
                        location=pos,
                        method="manual",
                        text="此处引用外部图片，请核对原件。",
                    )
                )
                continue
            if part.partname not in image_cache:
                try:
                    with Image.open(BytesIO(part.blob)) as image:
                        if image.width * image.height > 48_000_000:
                            raise ValueError("oversized image")
                        image.thumbnail((2400, 2400))
                        found, unreadable = recognize_image(
                            image.convert("RGB"), "", []
                        )
                        image_cache[part.partname] = (
                            [(b.text, b.confidence) for b in found],
                            unreadable,
                        )
                except (
                    UnidentifiedImageError,
                    ValueError,
                    Image.DecompressionBombError,
                ):
                    image_cache[part.partname] = [], True
            lines, unreadable = image_cache[part.partname]
            for j, (text, confidence) in enumerate(lines, 1):
                blocks.append(
                    SourceBlock(
                        location=f"{pos} · OCR 第 {j} 行",
                        text=text,
                        method="ocr",
                        confidence=confidence,
                    )
                )
            if unreadable:
                blocks.append(
                    SourceBlock(
                        location=pos,
                        method="manual",
                        text="此图片中的内容需对照原件人工核验。",
                    )
                )

    def table_rows(table, name):
        visited = set()
        for number, row in enumerate(table.rows, 1):
            location = f"{name} 第 {number} 行"
            cells = []
            additions = []
            for column, cell in enumerate(row.cells, 1):
                element = cell._tc
                if element in visited:
                    cells.append("")
                    continue
                visited.add(element)
                cells.append(cell.text.strip())
                additions.append((column, cell))
            if any(cells):
                text = (
                    "：".join(cells)
                    if len(cells) == 2
                    else "| " + " | ".join(cells) + " |"
                )
                blocks.append(SourceBlock(location=location, text=text, cells=cells))
            for column, cell in additions:
                for i, p in enumerate(cell.paragraphs, 1):
                    graphics(p, f"{location} · 第 {column} 列第 {i} 段")
                for i, nested in enumerate(cell.tables, 1):
                    table_rows(nested, f"{location} · 第 {column} 列内表 {i}")

    paragraph = table = 0
    for item in doc.iter_inner_content():
        if isinstance(item, Paragraph):
            paragraph += 1
            loc = f"正文第 {paragraph} 段"
            if item.text.strip():
                heading = item.style and item.style.name.startswith(("Heading", "标题"))
                blocks.append(
                    SourceBlock(location=loc, text=item.text, heading=bool(heading))
                )
            graphics(item, loc)
        elif isinstance(item, Table):
            table += 1
            table_rows(item, f"表 {table}")
    # Sections can reuse part files. Read each physical header or footer just once.
    with ZipFile(BytesIO(raw)) as archive:
        namespaces = {
            "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        }
        extra = [
            (name, kind)
            for name in sorted(archive.namelist())
            for prefix, kind in (
                ("word/header", "页眉"),
                ("word/footer", "页脚"),
                ("word/footnotes", "脚注"),
                ("word/endnotes", "尾注"),
            )
            if name.startswith(prefix) and name.endswith(".xml") and "/" not in name[5:]
        ]
        parser = etree.XMLParser(resolve_entities=False, no_network=True)
        for name, kind in extra:
            part = etree.fromstring(archive.read(name), parser=parser)
            identifier = name.split("/")[-1].split(".")[0]
            for i, p in enumerate(part.xpath(".//w:p", namespaces=namespaces), 1):
                text = "".join(p.xpath(".//w:t/text()", namespaces=namespaces)).strip()
                if text:
                    blocks.append(
                        SourceBlock(
                            location=f"{kind} {identifier} · 第 {i} 段", text=text
                        )
                    )
    return blocks
