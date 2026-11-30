"""ExportService - 导出服务"""

import logging
import re
from io import BytesIO
from datetime import datetime
from pathlib import Path

from backend.config import OUTPUT_DIR

logger = logging.getLogger(__name__)
INVALID_XML = re.compile(r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


class ExportService:
    """Markdown 报告导出服务"""

    _TASK_ID_PATTERN = re.compile(r"^analysis_(?:[0-9a-f]{8}|[0-9a-f]{32})$")

    @staticmethod
    def _safe_report_name(name: str) -> str | None:
        """Accept only a plain Markdown filename, never a path supplied by data."""
        candidate = Path(name)
        if candidate.name != name or candidate.suffix.lower() != ".md":
            return None
        return name

    @staticmethod
    async def export_reports(
        task_id: str, reports: dict, report_type: str = "all"
    ) -> list[dict]:
        """导出报告到文件"""
        if not ExportService._TASK_ID_PATTERN.fullmatch(task_id):
            raise ValueError("无效的任务标识")
        output_dir = Path(OUTPUT_DIR)
        output_dir.mkdir(parents=True, exist_ok=True)

        # 创建任务子目录
        task_dir = output_dir / task_id
        task_dir.mkdir(parents=True, exist_ok=True, mode=0o700)

        exported = []
        files = reports.get("files", [])

        for f in files:
            name = ExportService._safe_report_name(f.get("name", "report.md"))
            if not name:
                logger.warning("跳过不安全的报告文件名")
                continue
            normalized_type = report_type.strip().lower()
            normalized_name = name.lower()
            if normalized_type not in {"", "all"} and normalized_type not in {
                normalized_name,
                normalized_name.removesuffix(".md"),
            }:
                continue
            content = f.get("content", "")
            file_path = task_dir / name
            try:
                file_path.write_text(content, encoding="utf-8")
                exported.append(
                    {
                        "name": name,
                        "path": str(file_path),
                    }
                )
                logger.info(f"导出报告: {file_path}")
            except OSError:
                logger.exception("写入报告失败 %s", name)
                raise

        return exported

    @staticmethod
    async def export_single(task_id: str, filename: str, content: str) -> dict:
        """导出单个文件"""
        if not ExportService._TASK_ID_PATTERN.fullmatch(task_id):
            raise ValueError("无效的任务标识")
        safe_name = ExportService._safe_report_name(filename)
        if not safe_name:
            raise ValueError("报告文件名必须是 .md 文件名")
        output_dir = Path(OUTPUT_DIR) / task_id
        output_dir.mkdir(parents=True, exist_ok=True)
        file_path = output_dir / safe_name
        file_path.write_text(content, encoding="utf-8")
        return {"name": filename, "path": str(file_path)}

    @staticmethod
    def _markdown_table_row(line: str) -> list[str]:
        return [
            cell.strip().replace("\\|", "|").replace("<br>", "\n")
            for cell in re.split(r"(?<!\\)\|", line.strip()[1:-1])
        ]

    @staticmethod
    def _add_markdown(document, content: str) -> None:
        """Render generated Markdown as editable Word paragraphs and tables."""
        from docx.oxml import OxmlElement
        from docx.shared import Cm

        # xml:char excludes form feed and other controls produced by some OCR engines.
        content = INVALID_XML.sub("", content)
        content = re.sub(r"\*\*(.+?)\*\*", r"\1", content)
        lines = content.splitlines()
        index = 0
        separator = re.compile(r"\|?\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+\|?")
        while index < len(lines):
            line = lines[index].strip()
            if not line or line in {"---", "-", "**"}:
                index += 1
                continue

            if (
                line.startswith("|")
                and index + 1 < len(lines)
                and separator.fullmatch(lines[index + 1].strip())
            ):
                rows = []
                while index < len(lines) and lines[index].strip().startswith("|"):
                    candidate = lines[index].strip()
                    if not separator.fullmatch(candidate):
                        rows.append(ExportService._markdown_table_row(candidate))
                    index += 1
                if rows:
                    columns = max(len(row) for row in rows)
                    table = document.add_table(rows=1, cols=columns)
                    table.style = "Table Grid"
                    table.rows[0]._tr.get_or_add_trPr().append(
                        OxmlElement("w:tblHeader")
                    )
                    if rows[0][0] == "序号" and columns > 1:
                        table.autofit = False
                        weights = {"序号": 1.2, "招标要求": 6.5, "风险等级": 1.6, "人工确认": 1.6}
                        sizes = [weights.get(label, 2.4) for label in rows[0]]
                        sizes.extend([2.4] * (columns - len(sizes)))
                        for column, size in zip(table.columns, sizes):
                            column.width = Cm(16.6 * size / sum(sizes))
                    for col, value in enumerate(rows[0]):
                        cell = table.cell(0, col)
                        cell.width = table.columns[col].width
                        cell.text = value
                        for run in cell.paragraphs[0].runs:
                            run.bold = True
                    for values in rows[1:]:
                        row = table.add_row()
                        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
                        cells = row.cells
                        for col, value in enumerate(values[:columns]):
                            cells[col].width = table.columns[col].width
                            cells[col].text = value
                continue

            heading = re.match(r"^(#{1,3})\s+(.+)$", line)
            if heading:
                paragraph = document.add_heading(
                    heading.group(2).strip(), level=len(heading.group(1))
                )
                paragraph.paragraph_format.keep_with_next = True
                index += 1
                continue

            bullet = re.match(r"^[-*]\s+(?:\[([ xX])\]\s*)?(.+)$", line)
            if bullet:
                mark = ""
                if bullet.group(1):
                    mark = "☑ " if bullet.group(1).lower() == "x" else "☐ "
                document.add_paragraph(mark + bullet.group(2), style="List Bullet")
                index += 1
                continue

            clean = re.sub(r"\*\*(.*?)\*\*", r"\1", line)
            clean = re.sub(r"`([^`]+)`", r"\1", clean)
            paragraph = document.add_paragraph()
            if clean.startswith("*") and clean.endswith("*") and len(clean) > 2:
                paragraph.add_run(clean[1:-1]).italic = True
            else:
                paragraph.add_run(clean)
            index += 1

    @staticmethod
    def export_docx(reports: dict, title: str) -> bytes:
        """Build an editable copy of the saved analysis without a shared temporary file."""
        from docx import Document
        from docx.oxml.ns import qn
        from docx.shared import Cm, Pt, RGBColor

        document = Document()
        section = document.sections[0]
        section.page_width, section.page_height = Cm(21), Cm(29.7)
        section.left_margin = section.right_margin = Cm(2.2)
        section.top_margin = section.bottom_margin = Cm(2.1)
        for name, size in (
            ("Normal", 11),
            ("Title", 22),
            ("Heading 1", 16),
            ("Heading 2", 13),
            ("Heading 3", 12),
        ):
            style = document.styles[name]
            style.font.name = "Arial"
            style.font.size = Pt(size)
            style.font.color.rgb = RGBColor.from_string("202A32")
            fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
            for key in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme"):
                fonts.attrib.pop(qn("w:" + key), None)
            fonts.set(qn("w:eastAsia"), "Microsoft YaHei")
        title_style = document.styles["Title"]
        for border in title_style.element.xpath(".//w:pBdr"):
            border.getparent().remove(border)
        document.core_properties.title = "投标工作稿"
        document.core_properties.author = "BidPilot"
        document.add_paragraph("投标工作稿", style="Title")
        if title and title != "需人工确认":
            document.add_paragraph(INVALID_XML.sub("", title))
        document.add_paragraph("请逐项填写响应承诺，核对报价、偏离及证明材料后再定稿。")
        for report in reports.get("files", []):
            ExportService._add_markdown(document, report["content"])
        output = BytesIO()
        document.save(output)
        return output.getvalue()

    @staticmethod
    def list_outputs(task_id: str = "") -> list[dict]:
        """列出已导出的文件"""
        output_dir = Path(OUTPUT_DIR)
        if task_id:
            output_dir = output_dir / task_id
        if not output_dir.exists():
            return []
        results = []
        for f in sorted(output_dir.rglob("*.md")):
            results.append(
                {
                    "name": f.name,
                    "path": str(f),
                    "size": f.stat().st_size,
                    "modified": datetime.fromtimestamp(f.stat().st_mtime).strftime(
                        "%Y-%m-%d %H:%M"
                    ),
                }
            )
        return results
