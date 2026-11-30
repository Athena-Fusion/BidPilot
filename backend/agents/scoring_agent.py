"""ScoringAgent - 评分规则分析Agent"""

import re
from backend.agents.base_agent import BaseAgent, AgentContext, AgentResult
from backend.models.schemas import ScoringResult, ScoringItem


class ScoringAgent(BaseAgent):
    name = "ScoringAgent"
    description = "评分规则提取与分析Agent"

    async def run(self, context: AgentContext) -> AgentResult:
        if any("scored" in block for block in context.source_blocks):
            result = await self.mock_run(context)
            result.verified_source = True
            result.summary = "按招标原表提取。" + result.summary
            return result
        return await super().run(context)

    async def mock_run(self, context: AgentContext) -> AgentResult:
        text = context.tender_text
        scoring = ScoringResult()

        # 提取总分和分项分数
        total = re.search(r"总分[：:\s]*(\d+(?:\.\d+)?)", text)
        scoring.total_score = float(total.group(1)) if total else 0

        scoring.score_breakdown = ""
        self._read_score_sections(text, scoring)

        # 提取评分项
        table_rows = [b["scored"] for b in context.source_blocks if "scored" in b]
        if any(b.get("cells") for b in context.source_blocks):
            items = [
                ScoringItem(
                    **{
                        **r,
                        "weight": "高"
                        if r["score"] >= 10
                        else "中"
                        if r["score"] >= 5
                        else "低",
                    }
                )
                for r in table_rows
                if not r["category"]
            ]
            categories = [r for r in table_rows if r["category"]]
            if categories:
                scoring.score_breakdown = " + ".join(
                    f"{r['item']}{r['score']:g}{r['unit']}" for r in categories
                )
        else:
            items = self._extract_scoring_items(text)
        scoring.items = items

        # 识别高权重项
        scoring.high_value_items = [
            item
            for item in items
            if item.score >= 10
            or (scoring.total_score > 0 and item.score / scoring.total_score >= 0.1)
        ]

        # 生成策略摘要
        scoring.strategy_summary = self._build_strategy_summary(scoring)

        return AgentResult(
            agent=self.name,
            output=scoring.model_dump(),
            summary=f"{scoring.score_breakdown or '分项分值待核对'}，高权重项{len(scoring.high_value_items)}个",
            references=list(dict.fromkeys(r["location"] for r in table_rows))
            or ["招标文件正文"],
        )

    def _read_score_sections(self, text: str, scoring: ScoringResult) -> None:
        headings = list(
            re.finditer(r"(技术|商务|价格)部分\s*[（(](\d+(?:\.\d+)?)分[）)]", text)
        )
        score_fields = {
            "技术": "technical_score",
            "商务": "business_score",
            "价格": "price_score",
        }
        if not headings:
            return
        scoring.score_breakdown = " + ".join(f"{m[1]}{m[2]}分" for m in headings)
        for idx, heading in enumerate(headings):
            category, points = heading.groups()
            stated = float(points)
            setattr(scoring, score_fields[category], stated)
            end = headings[idx + 1].start() if idx + 1 < len(headings) else len(text)
            section = re.split(r"(?m)^#{1,2}\s", text[heading.end() : end], maxsplit=1)[
                0
            ]
            rows = self._extract_scoring_items(section)
            subtotal = sum(item.score for item in rows if item.unit == "分")
            if rows and abs(subtotal - stated) > 0.0001:
                scoring.warnings.append(
                    f"{category}部分标注{stated:g}分，已提取的明细合计{subtotal:g}分，请核对原文。"
                )

    def _extract_scoring_items(self, text: str) -> list[ScoringItem]:
        """从表格中提取评分项"""
        items = []
        header = {}
        for line in text.splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 3:
                if line.strip() and not re.fullmatch(
                    r"[—–-]\s*\d+\s*[—–-]", line.strip()
                ):
                    header = {}
                continue
            normalized = [
                re.sub(r"\s", "", c).replace("（", "(").replace("）", ")")
                for c in cells
            ]
            names = {
                "评分项",
                "评分项目",
                "评审因素",
                "评分因素",
                "评分指标",
                "评审项目",
            }
            amounts = {
                "分值",
                "分数",
                "满分",
                "最高分",
                "权重(%)",
                "权重（％）",
                "权重",
            }
            if names.intersection(normalized) and amounts.intersection(normalized):
                header = {
                    "name": next(i for i, c in enumerate(normalized) if c in names),
                    "amount": next(i for i, c in enumerate(normalized) if c in amounts),
                }
                header["percent"] = normalized[header["amount"]].startswith("权重")
                header["criteria"] = next(
                    (
                        i
                        for i, c in enumerate(normalized)
                        if c
                        in {"评分标准", "评分准则", "评分细则", "评审标准", "评分说明"}
                    ),
                    None,
                )
                continue
            embedded_at = next(
                (
                    i
                    for i, c in enumerate(cells)
                    if re.fullmatch(
                        r".{1,85}?[（(]\s*\d+(?:\.\d+)?\s*分\s*[）)].{0,4}", c
                    )
                ),
                None,
            )
            unit = "分"
            if embedded_at is not None:
                match = re.fullmatch(
                    r"(.{1,85}?)[（(]\s*(\d+(?:\.\d+)?)\s*分\s*[）)].{0,4}",
                    cells[embedded_at],
                )
                name, score, desc = (
                    match[1].strip(),
                    float(match[2]),
                    "；".join(cells[embedded_at + 1 :]),
                )
            elif header and max(header["name"], header["amount"]) < len(cells):
                name, value = cells[header["name"]], cells[header["amount"]]
                if not name or not re.fullmatch(r"\d+(?:\.\d+)?[分%％]?", value):
                    continue
                index = header["criteria"]
                desc = cells[index] if index is not None and index < len(cells) else ""
                score = float(value.rstrip("分%％"))
                unit = "%" if header["percent"] else "分"
            else:
                continue

            # 跳过表头
            if name in ["评分项", "项"] or "评分标准" in name:
                continue

            # 识别★号
            is_star = "★" in name
            strategy = ""
            if is_star:
                strategy = "核对原文中★标记的定义和响应条件"
            elif score >= 10:
                strategy = "核对各档评分标准和佐证材料"

            items.append(
                ScoringItem(
                    item=name,
                    unit=unit,
                    score=score,
                    weight="高" if score >= 10 else ("中" if score >= 5 else "低"),
                    description=desc[:200],
                    strategy=strategy,
                )
            )

        return items

    def _build_strategy_summary(self, scoring: ScoringResult) -> str:
        if not scoring.items and not scoring.score_breakdown:
            return "未识别到评分明细，请补充评分表或定位原文件中的评分标准。"
        parts = []
        if scoring.technical_score > max(scoring.business_score, scoring.price_score):
            parts.append(f"技术分{scoring.technical_score}分占比最高，是得分关键")
        if scoring.high_value_items:
            star_items = [
                i
                for i in scoring.high_value_items
                if "★" in i.item or "实质性" in i.strategy
            ]
            if star_items:
                parts.append(
                    f"其中{len(star_items)}项带★标记或涉及实质性要求，请核对原文定义"
                )
        parts.append("建议技术方案重点覆盖高权重评分项")
        return "；".join(parts)

    async def llm_run(self, context: AgentContext, llm_output: str) -> AgentResult:
        try:
            from backend.utils.json_parser import extract_json

            data = extract_json(llm_output)

            baseline = await self.mock_run(context)
            scoring = ScoringResult(**baseline.output)
            sources = context.source_blocks or [
                {"text": line, "location": f"第 {i} 行"}
                for i, line in enumerate(context.tender_text.splitlines(), 1)
            ]
            known = {item.item for item in scoring.items}
            added = []
            for candidate in data.get("items", data.get("评分项", [])):
                if not isinstance(candidate, dict):
                    continue
                name = candidate.get("item", candidate.get("评分项", ""))
                if not isinstance(name, str) or not name.strip() or name in known:
                    continue
                # Accept only a named factor with its own explicit point ceiling.
                # A per-person or per-certificate award is not the factor's ceiling.
                pattern = re.compile(
                    re.escape("".join(name.split()))
                    + r"[（(：:，,]*(?:本项)?(?:最高(?:可)?(?:得)?|满分|上限为|分值为)?"
                    r"(\d+(?:\.\d+)?)(分|[%％])(?:[）)。；;，,]|$)"
                )
                for source in sources:
                    match = pattern.search("".join(source["text"].split()))
                    if not match or float(match[1]) != candidate.get(
                        "score", candidate.get("分值")
                    ):
                        continue
                    points = float(match[1])
                    item = ScoringItem(
                        item=name,
                        score=points,
                        unit="%" if match[2] in "%％" else "分",
                        location=source["location"],
                        description=match[0],
                        weight="高" if points >= 10 else "中" if points >= 5 else "低",
                    )
                    scoring.items.append(item)
                    if points >= 10 or (
                        scoring.total_score and points / scoring.total_score >= 0.1
                    ):
                        scoring.high_value_items.append(item)
                    known.add(name)
                    added.append(item.location)
                    break
            if not added:
                return await self.rule_fallback(context)
            scoring.strategy_summary = self._build_strategy_summary(scoring)
            return AgentResult(
                agent=self.name,
                output=scoring.model_dump(),
                summary=f"按原文核对评分项，共{len(scoring.items)}项。",
                references=list(dict.fromkeys(added)),
            )
        except Exception as e:
            self.logger.warning(
                "LLM 提取评分规则解析失败 (%s)，将退回到规则模式提取", type(e).__name__
            )
            return await self.rule_fallback(context)

    def _build_prompt(self, context: AgentContext) -> str:
        return f"""请从以下招标文件中提取评分规则，包括技术分、商务分、价格分及各评分项的分值和评分标准。

请以 JSON 格式返回，包含字段：total_score, technical_score, business_score, price_score, items (包含 item, score, weight, description, strategy) 和 strategy_summary。

招标文件内容：
{context.model_text}"""

    def _build_system_prompt(self) -> str:
        return "你是投标评分分析专家。请准确提取评分规则，识别高权重项和★号实质性要求。"
