"""Attach complete starred requirements to their original physical source blocks."""

import re

from backend.services.table_scores import PAGE, annotate_scores, printed_label

NUMBER = r"(?:[（(][一二三四五六七八九十\d]+[）)]|[一二三四五六七八九十\d]+[、）).．](?!\d))"
MARKED = re.compile(rf"^(?:[-*]\s+)?(?:{NUMBER}\s*)?(?:[^。；：:★|]{{1,24}}[：:]\s*)?★(?!号|标记)")
BOUNDARY = re.compile(rf"^(?:{NUMBER}|第[一二三四五六七八九十\d]+[章节]|#|[-*]\s)")


def project_bond_waiver(context):
    """Return an explicit project-wide exemption with its archived source location."""
    exemption = re.compile(r"本(?:项目|次采购|次招标)\s*(?:不收取|免收|不要求缴纳)\s*投标保证金(?=[。；;！]|\s*$)")
    payable = re.compile(r"本(?:项目|次采购|次招标)\s*(?:须|应|需|要求)?(?:缴纳|收取|提交)投标保证金")
    if payable.search(context.tender_text):
        return None
    blocks = context.source_blocks or [{"text": line} for line in context.tender_text.splitlines()]
    for block in blocks:
        match = exemption.search(block.get("text", ""))
        if match:
            prefix = re.split(r"[。；;！]", block["text"][:match.start()])[-1]
            if not re.search(r"如果|若|如属于|如符合|仅限|对于|除非", prefix):
                return match.group(), block.get("location", "")
    return None


def annotate_source_blocks(blocks):
    annotate_scores(blocks)
    for index, block in enumerate(blocks):
        text = block["text"].strip()
        if block.get("cells"):
            cells = [cell.strip() for cell in block["cells"] if cell.strip()]
            if not block.get("scored") and any(MARKED.match(cell) for cell in cells):
                block["starred"] = {"text": " | ".join(cells), "continuations": []}
            continue
        if not MARKED.match(text):
            continue
        indices = []
        # Digital PDF blocks represent physical lines. DOCX and text blocks
        # already preserve the source paragraph boundaries.
        if block.get("page"):
            listed = text.endswith(("：", ":"))
            numbered = bool(re.match(NUMBER, text.lstrip("★")))
            next_subitem = 1
            last_page = block["page"]
            for j in range(index + 1, len(blocks)):
                following = blocks[j]
                part = following["text"].strip()
                page = following.get("page")
                if (not page or page not in (last_page, last_page + 1)
                        or following.get("supplement") != block.get("supplement")
                        or following.get("cells") or following.get("heading")):
                    break
                last_page = page
                if PAGE.fullmatch(part) or not part:
                    continue
                # A numbered heading ending in a colon can introduce (1), (2) ... subitems.
                child = re.match(r"^[（(](\d+)[）)]", part) if listed else None
                subitem = child and not text.startswith(("(", "（")) and int(child[1]) == next_subitem
                if subitem:
                    next_subitem += 1
                if MARKED.match(part) or (BOUNDARY.match(printed_label(part)) and not subitem):
                    break
                if not listed and not numbered and text.endswith(("。", "；", ";")):
                    break
                if text.endswith(("。", "；", ";", "：", ":")):
                    text += "\n"
                elif text[-1:].isascii() and text[-1:].isalnum() and part[:1].isascii() and part[:1].isalnum():
                    text += " "
                text += part
                indices.append(j)
        block["starred"] = {"text": text, "continuations": indices}
    return blocks
