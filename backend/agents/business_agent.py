"""BusinessAgent - 商务响应Agent"""

import re

from backend.agents.base_agent import BaseAgent, AgentContext, AgentResult
from backend.models.schemas import BusinessResponse, BusinessItem
from backend.services.table_scores import PAGE


class BusinessAgent(BaseAgent):
    name = "BusinessAgent"
    description = "商务响应生成Agent"

    async def mock_run(self, context: AgentContext) -> AgentResult:
        text = context.tender_text
        items = []

        clauses = (
            "服务周期",
            "服务期限",
            "建设周期",
            "付款方式",
            "质保期",
            "培训要求",
            "售后服务",
            "知识产权",
            "保密条款",
            "验收标准",
        )
        lines = text.splitlines()
        paginated = any(block.get("page") for block in context.source_blocks)
        for idx, line in enumerate(lines):
            heading = re.sub(
                r"^[\s#*-]*(?:第[一二三四五六七八九十]+章|[（(][一二三四五六七八九十]+[）)]|\d+(?:\.\d+)*[.、]?)?\s*★?\s*",
                "",
                line,
            ).strip()
            label, _, value = heading.replace(":", "：", 1).partition("：")
            if label.strip() not in clauses:
                continue
            if not value.strip():
                body = []
                for following in lines[idx + 1 :]:
                    if PAGE.fullmatch(following.strip()):
                        continue
                    if re.match(
                        r"\s*(?:#|第[一二三四五六七八九十\d]+[章节条]|[（(][一二三四五六七八九十]+[）)]|[一二三四五六七八九十]+、|\d+\.\d+\s+(?!\s*年)|[-*]?\s*[^：:]{1,12}[：:])",
                        following,
                    ):
                        break
                    if following.strip():
                        if paginated and body and not body[-1].endswith(("。", "；", ";")) and not re.match(r"\s*\d+[、.．](?!\d)", following):
                            body[-1] += following.strip()
                        else:
                            body.append(following.strip())
                value = "\n".join(body)
            if value.strip():
                items.append(
                    BusinessItem(
                        clause=label.strip(),
                        requirement=value.strip(),
                        response="待商务负责人核对条款并填写承诺。",
                        needs_review=True,
                    )
                )

        br = BusinessResponse(
            items=items, summary=f"已提取{len(items)}项商务条款，响应内容待核验。"
        )
        return AgentResult(
            agent=self.name,
            output=br.model_dump(),
            summary=f"生成{len(items)}项商务响应",
            references=["business_response_template.md"],
        )

    async def llm_run(self, context: AgentContext, llm_output: str) -> AgentResult:
        try:
            from backend.utils.json_parser import extract_json

            data = extract_json(llm_output)

            items_data = data.get("items", [])
            items = []
            for item in items_data:
                if not isinstance(item, dict):
                    continue
                clause = item.get("clause", item.get("条款", ""))
                requirement = item.get("requirement", item.get("要求", ""))
                if not clause or not context.contains_quote(requirement):
                    continue
                items.append(
                    BusinessItem(
                        clause=clause,
                        requirement=requirement,
                        response="待商务负责人核对条款并填写承诺。",
                        needs_review=True,
                    )
                )

            if not items:
                raise ValueError("未提取到任何有效的商务响应")

            br = BusinessResponse(
                items=items,
                summary=f"共{len(items)}项可定位的商务条款，响应承诺待核验。",
            )
            return AgentResult(
                agent=self.name,
                output=br.model_dump(),
                summary=f"生成{len(items)}项商务响应（LLM）",
                references=["LLM商务分析"],
            )
        except Exception as e:
            self.logger.warning("LLM 商务响应解析失败 (%s)，将退回到规则模式提取", type(e).__name__)
            return await self.rule_fallback(context)

    def _build_prompt(self, context: AgentContext) -> str:
        return f"""请从以下招标文件中提取关键商务条款并生成响应：
{context.model_text}

请返回 JSON 对象，其中 items 的每项包含 clause（条款类型）和 requirement（逐字摘录的原文）。"""

    def _build_system_prompt(self) -> str:
        return "你是投标商务响应专家。不确定内容标注'需人工确认'。"
