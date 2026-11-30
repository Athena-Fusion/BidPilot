"""读取招标文件并保留可复核的原文位置。"""

from pathlib import Path

from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from backend.config import SAMPLE_TENDERS_DIR
from backend.services.mock_data_service import MockDataService


class DocumentReadError(ValueError):
    """文件存在，但无法从中取得可分析的正文。"""


class SourceBlock(BaseModel):
    location: str
    text: str
    cells: list[str] | None = None
    heading: bool = False
    page: int | None = None
    grid: list[int] | None = None
    row_in_table: int | None = None
    method: str | None = None
    confidence: float | None = None
    supplement: int | None = None
    volume: int | None = None
    volume_name: str | None = None


class DocumentLoader:
    SUPPORTED_EXTENSIONS = {".txt", ".md", ".docx", ".pdf"}

    @staticmethod
    def sample_path(tender_id: str) -> Path:
        sample = MockDataService.get_by_id(tender_id)
        if sample is None:
            raise FileNotFoundError("未找到示例招标文件")
        return Path(SAMPLE_TENDERS_DIR) / sample.file_name

    @staticmethod
    async def load_from_sample(tender_id: str) -> str:
        return DocumentLoader.sample_path(tender_id).read_text(encoding="utf-8")

    @staticmethod
    async def load_from_upload(file_path: str) -> str:
        return DocumentLoader.analysis_text(await DocumentLoader.upload_blocks(file_path))

    @staticmethod
    async def upload_blocks(file_path: str):
        from backend.services.worksheet_service import cached_blocks

        path = Path(file_path)
        raw = await run_in_threadpool(path.read_bytes)
        return await run_in_threadpool(cached_blocks, path, raw)

    @staticmethod
    def analysis_text(blocks):
        lines = []
        for block in blocks:
            if block.cells:
                cells = ["".join(cell.splitlines()) for cell in block.cells]
                lines.append(
                    "：".join(cells)
                    if len(cells) == 2
                    else "| " + " | ".join(cells) + " |"
                )
            else:
                lines.append(block.text)
        return "\n".join(lines)

    @staticmethod
    def read_blocks(path: Path, original: bytes | None = None) -> list[SourceBlock]:
        raw = path.read_bytes() if original is None else original
        ext = path.suffix.lower()
        blocks = []
        try:
            if ext in {".txt", ".md"}:
                encoding = (
                    "utf-16"
                    if raw.startswith((b"\xff\xfe", b"\xfe\xff"))
                    else "utf-8-sig"
                )
                for line, text in enumerate(raw.decode(encoding).splitlines(), 1):
                    if text.strip():
                        blocks.append(SourceBlock(location=f"第 {line} 行", text=text))
            elif ext == ".docx":
                from backend.services.word_reader import read_word

                blocks = read_word(raw)
            elif ext == ".pdf":
                from backend.services.pdf_reader import read_pdf

                blocks = read_pdf(raw)
            else:
                raise DocumentReadError("请使用 TXT、Markdown、DOCX 或 PDF 文件。")
        except UnicodeDecodeError as exc:
            raise DocumentReadError(
                "文本编码无法识别，请另存为 UTF-8 后重新上传。"
            ) from exc
        except DocumentReadError:
            raise
        except Exception as exc:
            raise DocumentReadError(
                "无法读取文件，请确认文件可以正常打开且未加密。"
            ) from exc
        if not blocks or any("\x00" in block.text for block in blocks):
            raise DocumentReadError(
                "未提取到可分析的正文。扫描件请先进行 OCR 文字识别。"
            )
        return blocks

    @staticmethod
    def list_samples() -> list[dict]:
        return [
            {"file_name": p.name, "file_path": str(p), "size": p.stat().st_size}
            for p in sorted(Path(SAMPLE_TENDERS_DIR).glob("*"))
            if p.suffix in {".md", ".txt"}
        ]
