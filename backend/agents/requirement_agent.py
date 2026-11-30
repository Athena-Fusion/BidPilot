"""RequirementAgent - 资格要求提取Agent"""

import re
from backend.agents.base_agent import BaseAgent, AgentContext, AgentResult
from backend.models.schemas import RequirementItem


class RequirementAgent(BaseAgent):
    name = "RequirementAgent"
    description = "资格要求提取与分析Agent"

    async def run(self, context: AgentContext) -> AgentResult:
        if context.source_blocks and self._numbered_qualifications(context.tender_text):
            result = await self.mock_run(context)
            result.verified_source = True
            result.summary = "按招标文件编号资格清单提取。" + result.summary
            return result
        return await super().run(context)

    async def mock_run(self, context: AgentContext) -> AgentResult:
        text = context.tender_text
        requirements = []

        # 提取资格条件段落
        qual_section = self._extract_section(text, "资格")

        # 按行分析资格要求
        lines = qual_section.split("\n") if qual_section else text.split("\n")
        numbered = self._numbered_qualifications(text)
        if numbered:
            lines = numbered
        elif not qual_section:
            external = [
                b
                for b in context.source_blocks
                if b.get("cells")
                and any(
                    "资格" in value
                    and re.search(r"详见.{0,16}(?:招标|采购)公告", value)
                    for value in b["cells"]
                )
            ]
            if external:
                where = external[0]["location"]
                note = f"{where}将申请人资格要求指向另行发布的公告。请取得招标公告正文，核对其中的资格细则。"
                context.source_note = " ".join(
                    filter(None, [context.source_note, note])
                )
                return AgentResult(
                    agent=self.name, output=[], summary=note, references=[where]
                )

        # 高风险关键词
        high_risk_kw = ["无效投标", "废标", "实质性要求", "★", "不得", "不接受"]
        medium_risk_kw = ["必须", "须", "业绩", "资质", "证书", "认证", "社保", "纳税"]

        for line in lines:
            line = line.strip()
            if not line or len(line) < 5:
                continue
            # 只处理看起来像要求的行
            if numbered or any(
                kw in line
                for kw in [
                    "具有",
                    "须",
                    "应当",
                    "不得",
                    "不接受",
                    "须具有",
                    "提供",
                    "参加",
                    "缴纳",
                    "依法",
                ]
            ):
                if not (qual_section or numbered) and not any(
                    word in line
                    for word in (
                        "投标人",
                        "资格",
                        "业绩",
                        "资质",
                        "联合体",
                        "项目经理",
                        "社保",
                        "税收",
                        "纳税",
                        "证书",
                        "认证",
                    )
                ):
                    continue
                req_type = self._classify_requirement(line)
                risk_level = "low"
                mandatory = False

                for kw in high_risk_kw:
                    if kw in line:
                        risk_level = "high"
                        mandatory = True
                        break
                if risk_level != "high":
                    for kw in medium_risk_kw:
                        if kw in line:
                            risk_level = "medium"
                            mandatory = True
                            break

                suggestion = self._get_suggestion(line, req_type)

                requirements.append(
                    RequirementItem(
                        requirement=line,
                        type=req_type,
                        mandatory=mandatory,
                        risk_level=risk_level,
                        suggestion=suggestion,
                    )
                )

        return AgentResult(
            agent=self.name,
            output=[r.model_dump() for r in requirements],
            summary=f"提取{len(requirements)}项资格要求，其中高风险{sum(1 for r in requirements if r.risk_level == 'high')}项",
            references=["招标文件原文"],
        )

    def _extract_section(self, text: str, keyword: str) -> str:
        """提取包含关键词的章节"""
        heading = r"^[ \t#]*第[一二三四五六七八九十\d]+章"
        match = re.search(heading + rf"[^\n]*{keyword}[^\n]*", text, re.MULTILINE)
        if not match:
            return ""
        return re.split(heading, text[match.end() :], maxsplit=1, flags=re.MULTILINE)[0]

    def _numbered_qualifications(self, text):
        from backend.services.table_scores import PAGE, printed_label

        lines = iter(text.splitlines())
        for line in lines:
            if re.fullmatch(
                r"(?:[一二三四五六七八九十]+[、.．])?(?:申请人|供应商|投标人)?的?资格(?:要求|条件)[：:]?",
                printed_label(line.strip()),
            ):
                break
        rows = []
        for line in lines:
            line = line.strip()
            if not line or PAGE.fullmatch(line):
                continue
            number = re.match(r"^(?:[（(](\d+)[）)]|(\d+)[.．、](?!\d))\s*", line)
            if number and int(number[1] or number[2]) == len(rows) + 1:
                rows.append(line[number.end() :])
            elif (
                not rows
                or re.match(
                    r"^(?:注[：:]|说明[：:]|第[一二三四五六七八九十]+[章节]|[一二三四五六七八九十]+[、.．])",
                    printed_label(line),
                )
                or rows[-1].endswith(("。", "；", ";"))
            ):
                break
            else:
                rows[-1] += line
        return rows

    def _classify_requirement(self, line: str) -> str:
        if "失信" in line:
            return "信用要求"
        elif "业绩" in line:
            return "业绩要求"
        elif "资质" in line or "认证" in line or "CMMI" in line or "ISO" in line:
            return "资质要求"
        elif "人员" in line or "项目经理" in line or "PMP" in line:
            return "人员要求"
        elif "联合体" in line:
            return "联合体要求"
        elif "社保" in line or "纳税" in line or "税收" in line:
            return "财务要求"
        else:
            return "基本资格"

    def _get_suggestion(self, line: str, req_type: str) -> str:
        if req_type == "业绩要求":
            return "需准备合同关键页、中标通知书或验收证明"
        elif req_type == "资质要求":
            return "需确认企业是否具备相关资质认证"
        elif req_type == "人员要求":
            return "需确认项目人员资质证书有效性"
        elif req_type == "联合体要求":
            return "注意本项目是否允许联合体投标"
        else:
            return "需人工确认是否满足"

    async def llm_run(self, context: AgentContext, llm_output: str) -> AgentResult:
        try:
            from backend.utils.json_parser import extract_json

            data = extract_json(llm_output)
            if not isinstance(data, list):
                # 如果返回了包裹着列表的字典，尝试提取列表
                if isinstance(data, dict):
                    for k, v in data.items():
                        if isinstance(v, list):
                            data = v
                            break
                if not isinstance(data, list):
                    raise ValueError("解析结果不是列表格式")

            requirements = []
            for item in data:
                if not isinstance(item, dict):
                    continue
                # 规范化键名
                req_text = item.get(
                    "requirement", item.get("content", item.get("要求", ""))
                )
                if not req_text or (context.source_blocks and not context.contains_quote(req_text)):
                    continue
                req_type = item.get("type", item.get("类型", ""))
                mandatory = item.get("mandatory", item.get("是否强制", True))
                if isinstance(mandatory, str):
                    mandatory = "是" in mandatory or "true" in mandatory.lower()
                risk_level = item.get("risk_level", item.get("风险等级", "low")).lower()
                if risk_level not in {"high", "medium", "low"}:
                    risk_level = "low"
                suggestion = item.get("suggestion", item.get("建议", "需人工确认"))

                requirements.append(
                    RequirementItem(
                        requirement=req_text,
                        type=req_type,
                        mandatory=mandatory,
                        risk_level=risk_level,
                        suggestion=suggestion,
                    )
                )

            if not requirements:
                raise ValueError("未提取到任何有效的资格要求")

            return AgentResult(
                agent=self.name,
                output=[r.model_dump() for r in requirements],
                summary=f"提取{len(requirements)}项资格要求（LLM），其中高风险{sum(1 for r in requirements if r.risk_level == 'high')}项",
                references=["招标文件原文"],
            )
        except Exception as e:
            self.logger.warning("LLM 提取资格要求解析失败 (%s)，将退回到规则模式提取", type(e).__name__)
            return await self.rule_fallback(context)

    def _build_prompt(self, context: AgentContext) -> str:
        return f"""请从以下招标文件中提取所有资格要求，标注类型（业绩/资质/人员/财务）、是否强制、风险等级和建议。

请返回 JSON 对象，requirements 数组中每项包含 requirement（逐字复制条款原文）、type、mandatory、risk_level、suggestion。

招标文件内容：
{context.model_text}"""

    def _build_system_prompt(self) -> str:
        return "你是投标资格分析专家。请准确提取资格要求，标注风险等级，不确定内容标注'需人工确认'。"
