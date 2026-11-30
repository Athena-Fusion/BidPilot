"""TenderParserAgent - 招标文件解析Agent"""

import re
from backend.agents.base_agent import BaseAgent, AgentContext, AgentResult
from backend.models.schemas import BasicInfo


class TenderParserAgent(BaseAgent):
    name = "TenderParserAgent"
    description = "招标文件基本信息提取Agent"

    async def mock_run(self, context: AgentContext) -> AgentResult:
        text = context.tender_text
        info = BasicInfo()

        # 提取项目名称
        labels = re.findall(
            r"(?m)^[ \t]*(?:[-*][ \t]+)?项目名称[：:]+[ \t]*([^\n]*\S)[ \t]*$", text
        )
        m = next(
            (
                name
                for name in labels
                if name.strip().endswith(("项目", "工程", "服务", "采购"))
            ),
            None,
        )
        if m:
            info.project_name = m.strip(" ：:")
        elif labels:
            info.project_name = labels[0].strip(" ：:")

        # 提取采购人
        m = re.search(r"(?:采购人(?:名称)?|采购单位名称)[：:]+[ \t]*(.+)", text)
        if m:
            info.buyer = m.group(1).strip()

        money = r"(?:人民币[ \t]*)?[￥¥]?[ \t]*(\d[\d,，]*(?:\.\d+)?[ \t]*(?:亿|万)?元)"
        m = re.search(r"(?:预算(?:金额)?)[：:][ \t]*" + money, text)
        if m:
            info.budget = m.group(1)

        # 提取截止时间
        m = re.search(r"投标截止时间[：:][ \t]*(.+)", text)
        if m:
            info.deadline = m.group(1).strip()

        # 提取建设周期
        m = re.search(r"(?:建设周期|服务周期|服务期限)[：:][ \t]*(.+)", text)
        if m:
            info.service_period = m.group(1).strip()

        # 提取交付地点
        m = re.search(r"交付地点[：:][ \t]*(.+)", text)
        if m:
            info.delivery_location = m.group(1).strip()

        # 提取保证金
        m = re.search(r"保证金[：:][ \t]*(.+)", text)
        if m:
            amount = re.match(money, m.group(1))
            info.bid_bond = amount.group(1) if amount else m.group(1).strip()

        # 提取采购范围
        m = re.search(r"采购范围[：:][ \t]*(.+)", text)
        if m:
            info.procurement_scope = m.group(1).strip()

        # 识别项目类型
        if "智慧园区" in text:
            info.project_type = "智慧园区"
        elif "数据中台" in text or "数据治理" in text:
            info.project_type = "数据中台"
        elif "政务服务" in text or "行政审批" in text:
            info.project_type = "政务服务"
        else:
            info.project_type = "信息化项目"

        self._read_structured_fields(context.source_blocks, info)
        from backend.services.source_clauses import project_bond_waiver
        waived = project_bond_waiver(context)
        if waived:
            info.bid_bond = waived[0]

        # 未识别字段标注
        for field in ["project_name", "buyer", "budget", "deadline"]:
            if not getattr(info, field):
                setattr(info, field, "需人工确认")

        return AgentResult(
            agent=self.name,
            output=info.model_dump(),
            summary=f"提取项目基本信息：{info.project_name}，预算{info.budget}，类型{info.project_type}",
            references=["招标文件正文"],
        )

    def _read_structured_fields(self, blocks, info):
        from backend.services.table_scores import printed_label

        for index, block in enumerate(blocks):
            if not info.service_period and block.get("starred") and re.search(
                r"★\s*(?:服务期限|服务周期)[：:]\s*$", block["text"]
            ):
                info.service_period = "详见" + block["location"] + "的服务期限条款"
            cells = [
                printed_label(re.sub(r"\s*\n\s*", "", s).strip())
                for s in block.get("cells", [])
            ]
            if "采购人" in cells and not info.buyer:
                after = [s for s in cells[cells.index("采购人") + 1 :] if s]
                if len(after) == 1:
                    info.buyer = after[0]
            kind = re.fullmatch(r"项目类型[：:]\s*(.{1,40})", block["text"].strip())
            if kind:
                info.project_type = kind[1].strip()
            # Read only the procurement plan. Quote forms may repeat a line-item budget.
            plan = "采购项目名称" in cells and "采购计划编号" in cells
            lots = "包号" in cells and "采购需求" in cells
            if not (plan or lots) or index + 1 >= len(blocks):
                continue
            next_cells = blocks[index + 1].get("cells") or []
            if len(next_cells) != len(cells):
                continue
            if plan:
                name = re.sub(
                    r"\s*\n\s*", "", next_cells[cells.index("采购项目名称")]
                ).strip()
                if name and not info.project_name:
                    info.project_name = name
            more_rows = index + 2 < len(blocks) and blocks[index + 2].get("cells")
            if more_rows:
                continue
            for heading, value in zip(cells, next_cells):
                unit = re.fullmatch(r"预算金额[（(](万?元)[）)]", heading)
                if (
                    unit
                    and not info.budget
                    and re.fullmatch(r"\d[\d,.，]*", value.strip())
                ):
                    info.budget = value.strip() + unit[1]

    async def llm_run(self, context: AgentContext, llm_output: str) -> AgentResult:
        try:
            from backend.utils.json_parser import extract_json

            data = extract_json(llm_output)

            baseline = await self.mock_run(context)
            info = BasicInfo(**baseline.output)
            labels = {
                "project_name": ("项目名称", "采购项目名称"),
                "buyer": ("采购人", "采购单位", "采购单位名称", "采购人名称", "业主"),
                "budget": ("预算", "预算金额", "采购预算", "项目预算"),
                "deadline": ("投标截止时间", "递交投标文件截止时间", "截止时间"),
                "service_period": ("建设周期", "服务周期", "服务期限", "工期"),
                "delivery_location": ("交付地点", "实施地点"),
                "bid_bond": ("投标保证金", "保证金"),
                "procurement_scope": ("采购范围", "采购内容"),
                "project_type": ("项目类型",),
            }
            source_lines = [
                "".join(line.split()) for line in context.tender_text.splitlines()
            ]
            matched = False
            for field, aliases in labels.items():
                value = next((data[k] for k in (field, *aliases) if data.get(k)), None)
                if not isinstance(value, str) or not value.strip():
                    continue
                value = value.strip()
                compact = "".join(value.split())
                if (
                    compact == "".join(getattr(info, field).split())
                    and value != "需人工确认"
                    and field != "project_type"
                ):
                    matched = True
                    continue
                field_names = "|".join(map(re.escape, aliases))
                claim = re.compile(
                    r"(?:^|[-*|]|[：:])(?:"
                    + field_names
                    + r")[：:|](?:人民币)?"
                    + re.escape(compact)
                    + r"(?:$|[|；;。])"
                )
                if any(claim.search(line) for line in source_lines):
                    if (
                        getattr(info, field) in {"", "需人工确认"}
                        or field == "project_type"
                    ):
                        setattr(info, field, value)
                    matched = True
            if not matched:
                return await self.rule_fallback(context)

            return AgentResult(
                agent=self.name,
                output=info.model_dump(),
                summary=f"提取项目基本信息（LLM）：{info.project_name}，预算{info.budget}，类型{info.project_type}",
                references=["招标文件正文"],
            )
        except Exception as e:
            self.logger.warning(
                "LLM 提取基本信息解析失败 (%s)，将退回到规则模式提取", type(e).__name__
            )
            return await self.rule_fallback(context)

    def _build_prompt(self, context: AgentContext) -> str:
        return f"""请从以下招标文件中提取基本信息，包括项目名称、采购人、预算、截止时间、服务周期、交付地点、保证金、采购范围。

招标文件内容：
{context.model_text}

请以JSON格式返回。"""

    def _build_system_prompt(self) -> str:
        return "你是招标文件解析专家。请从招标文件中准确提取基本信息，不确定的内容标注'需人工确认'。"
