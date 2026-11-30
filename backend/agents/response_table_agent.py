"""ResponseTableAgent - 响应表/偏离表生成Agent"""

from backend.agents.base_agent import BaseAgent, AgentContext, AgentResult
from backend.models.schemas import ResponseTables, ResponseTableRow
from backend.services.source_clauses import MARKED


class ResponseTableAgent(BaseAgent):
    name = "ResponseTableAgent"
    description = "响应表和偏离表生成Agent"

    async def mock_run(self, context: AgentContext) -> AgentResult:
        tables = ResponseTables()

        business = context.previous_outputs.get("business_response", {}).get(
            "items", []
        )
        tables.technical_response = self._starred_rows(context)
        tables.business_response = self._pending_rows(
            [item["requirement"] for item in business]
        )
        tables.technical_deviation = tables.technical_response.copy()
        tables.business_deviation = tables.business_response.copy()

        total = (
            len(tables.technical_response)
            + len(tables.business_response)
            + len(tables.technical_deviation)
            + len(tables.business_deviation)
        )

        return AgentResult(
            agent=self.name,
            output=tables.model_dump(),
            summary=f"生成{total}条响应表记录，技术响应{len(tables.technical_response)}条，商务响应{len(tables.business_response)}条",
            references=["business_response_template.md"],
        )

    @staticmethod
    def _starred_rows(context):
        marked = [b for b in context.source_blocks if b.get("starred")]
        if not context.source_blocks:
            return ResponseTableAgent._pending_rows([
                line.strip() for line in context.tender_text.splitlines() if MARKED.match(line.strip())
            ])
        rows = ResponseTableAgent._pending_rows([b["starred"]["text"] for b in marked])
        for row, block in zip(rows, marked):
            location = block["location"]
            continuations = block["starred"]["continuations"]
            if continuations:
                location += " 至 " + context.source_blocks[continuations[-1]]["location"]
            row.source_location = location
        return rows

    @staticmethod
    def _pending_rows(requirements: list[str]) -> list[ResponseTableRow]:
        return [
            ResponseTableRow(
                id=i,
                tender_requirement=requirement,
                response="待填写并核验",
                deviation="需人工确认",
                proof="待提供证明材料",
                risk_level="medium",
            )
            for i, requirement in enumerate(requirements, 1)
        ]

    async def llm_run(self, context: AgentContext, llm_output: str) -> AgentResult:
        try:
            from backend.utils.json_parser import extract_json

            data = extract_json(llm_output)

            tables = ResponseTables()

            def parse_rows(raw_list):
                rows = []
                if not isinstance(raw_list, list):
                    return rows
                for idx, item in enumerate(raw_list, 1):
                    if not isinstance(item, dict):
                        continue
                    req = item.get("tender_requirement", item.get("招标要求", ""))
                    if not context.contains_quote(req):
                        continue
                    risk = item.get("risk_level", item.get("风险等级", "low")).lower()
                    if risk not in {"high", "medium", "low"}:
                        risk = "low"

                    rows.append(
                        ResponseTableRow(
                            id=len(rows) + 1,
                            tender_requirement=req,
                            response="待填写并核验",
                            deviation="需人工确认",
                            proof="待提供证明材料",
                            risk_level=risk,
                        )
                    )
                return rows

            model_rows = parse_rows(data.get("technical_response", []))
            tables.technical_response = self._starred_rows(context)
            compact_originals = ["".join(row.tender_requirement.split()) for row in tables.technical_response]
            for row in model_rows:
                quote = "".join(row.tender_requirement.split())
                if not any(quote in original for original in compact_originals):
                    row.id = len(tables.technical_response) + 1
                    tables.technical_response.append(row)
            tables.business_response = parse_rows(data.get("business_response", []))
            if not model_rows and not tables.business_response:
                raise ValueError("未取得可验证的模型摘录")
            # A tender-only analysis has no supplier evidence for a deviation decision.
            tables.technical_deviation = tables.technical_response.copy()
            tables.business_deviation = tables.business_response.copy()

            total = (
                len(tables.technical_response)
                + len(tables.business_response)
                + len(tables.technical_deviation)
                + len(tables.business_deviation)
            )

            if total == 0:
                raise ValueError("未生成任何响应表行")

            return AgentResult(
                agent=self.name,
                output=tables.model_dump(),
                summary=f"生成{total}条响应表记录（LLM），技术响应{len(tables.technical_response)}条，商务响应{len(tables.business_response)}条",
                references=["LLM响应表分析"],
            )
        except Exception as e:
            self.logger.warning("LLM 响应表生成解析失败 (%s)，将退回到规则模式提取", type(e).__name__)
            return await self.rule_fallback(context)

    def _build_prompt(self, context: AgentContext) -> str:
        return f"""请基于以下招标文件生成技术与商务响应表及偏离表：
{context.model_text}

请以 JSON 格式返回，包含以下字段：
- technical_response（含 tender_requirement 和 risk_level 的数组，要求必须逐字摘自原文）
- business_response（同上，商务条款）"""

    def _build_system_prompt(self) -> str:
        return "你是投标响应表专家。缺少投标人能力证明时，响应及偏离标注'需人工确认'。"
