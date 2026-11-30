"""Read scoring rows within their source table and retain their physical anchors."""

import re

NUMBER = re.compile(r"\d+(?:\.\d+)?(?:分|%|％)?")
EMBEDDED = re.compile(r"(.{1,85}?)[（(]\s*(\d+(?:\.\d+)?)\s*分\s*[）)][\s）)。.]*")
PAGE = re.compile(r"(?:[—–-]\s*\d+\s*[—–-]|[—–-]?\s*第\s*\d+\s*页\s*[—–-]?)")
NAMES = {"评分项", "评分项目", "评分因素", "评审因素", "评分指标", "评审项目", "评分点"}
AMOUNTS = {"分值", "最高分", "满分", "分数", "权重", "权重(%)"}
CRITERIA = {"评审标准", "评分标准", "评分准则", "评分细则", "评分说明"}


def compact(text):
    return re.sub(r"\s+", "", text).translate(str.maketrans("（）％", "()%"))


def printed_label(text):
    """Normalize headings printed as overlapping pairs of glyphs by some PDF producers."""
    pairs = re.findall(r"(.)\1", text)
    return (
        re.sub(r"(.)\1", r"\1", text)
        if len(pairs) >= 2 and len(pairs) * 2 >= len(text) * 0.8
        else text
    )


def annotate_scores(blocks):
    """Annotate fresh dictionaries without modifying the archived source or its indices."""
    header = None
    previous = None
    prior_table = None
    prior_page = None
    pending_categories = []
    for index, block in enumerate(blocks):
        cells = block.get("cells")
        if not cells:
            if not PAGE.fullmatch(block["text"].strip()):
                header = previous = prior_table = None
                pending_categories.clear()
            continue
        page = block.get("page")
        table = block["location"].rsplit(" 第 ", 1)[0]
        new_table = table != prior_table
        cross_page = bool(
            previous
            and page
            and prior_page == page - 1
            and block.get("row_in_table") == 1
        )
        embedded_continuation = (
            previous
            and page
            and prior_page == page - 1
            and any(EMBEDDED.fullmatch(s.strip()) for s in cells[:-1])
        )
        if new_table and not (cross_page or embedded_continuation):
            header = previous = None
            pending_categories.clear()
        prior_page, prior_table = page, table
        fields = [re.sub(r"\s*\n\s*", "", value).strip() for value in cells]
        present = [s for s in fields if s]
        labels = [compact(s) for s in fields]
        name_col = next((i for i, s in enumerate(labels) if s in NAMES), None)
        value_col = next((i for i, s in enumerate(labels) if s in AMOUNTS), None)
        desc_col = next((i for i, s in enumerate(labels) if s in CRITERIA), None)
        if name_col is not None and (value_col is not None or desc_col is not None):
            if desc_col is not None:
                for summary in pending_categories:
                    summary["category"] = True
            pending_categories.clear()
            header = (
                name_col,
                value_col,
                desc_col,
                value_col is not None and labels[value_col].startswith("权重"),
            )
            previous = None
            continue
        if not present:
            continue
        if header is None:
            continue
        name_col, value_col, desc_col, percent = header
        # Wrapped criteria and factor names at the beginning of the following physical page.
        if (
            cross_page
            and previous
            and desc_col is not None
            and len(present) <= 2
            and not any(NUMBER.fullmatch(s) or EMBEDDED.fullmatch(s) for s in present)
        ):
            if len(present) == 2:
                previous["item"] += present[0]
            previous["description"] += "\n" + present[-1]
            previous["continuations"].append(index)
            block["score_continuation"] = True
            continue
        unit = "%" if percent else "分"
        name = desc = amount = ""
        category = False
        embedded = next(
            ((i, m) for i, s in enumerate(fields[:-1]) if (m := EMBEDDED.fullmatch(s))),
            None,
        )
        # Shenzhen procurement templates change the physical grid with merged cells between pages.
        # Read a numbered factor, explicit weight, and criteria in that order when the header matches.
        if (
            percent
            and len(present) >= 3
            and present[0].isdigit()
            and NUMBER.fullmatch(present[-1])
            and len(set(present[1:-1])) == 1
        ):
            name, amount, category = present[1], present[-1], True
        elif (
            percent
            and desc_col is not None
            and len(present) >= 4
            and present[-4].isdigit()
            and NUMBER.fullmatch(present[-2])
        ):
            name, amount, desc = present[-3:]
        elif (
            value_col is not None
            and max(name_col, value_col) < len(fields)
            and NUMBER.fullmatch(fields[value_col])
        ):
            name, amount = fields[name_col], fields[value_col]
            desc = (
                fields[desc_col]
                if desc_col is not None and desc_col < len(fields)
                else ""
            )
        elif embedded:
            pos, match = embedded
            name, amount = match.groups()
            desc = "；".join(s for s in fields[pos + 1 :] if s)
            unit = "分"
        if name and amount:
            previous = {
                "item": name.strip(),
                "score": float(amount.rstrip("分%％")),
                "unit": unit,
                "description": desc,
                "source_id": index,
                "location": block["location"],
                "category": False,
                "continuations": [],
            }
            block["scored"] = previous
            if category:
                pending_categories.append(previous)
            else:
                pending_categories.clear()
    return blocks
