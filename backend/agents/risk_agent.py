"""RiskAgent - 废标风险识别Agent"""
import re
from backend.services.source_clauses import project_bond_waiver
from backend.agents.base_agent import BaseAgent, AgentContext, AgentResult
from backend.models.schemas import RiskItem


class RiskAgent(BaseAgent):
    name = "RiskAgent"
    description = "废标风险识别Agent"

    async def mock_run(self, context: AgentContext) -> AgentResult:
        text = context.tender_text
        risks = []

        # 引用触发该项检查的原文，保留金额、例外及否定条件。
        rules = [
            (r"超过(?:采购|项目)?预算", "报价上限", "价格废标风险", "high", "按原文核对报价上限及计价范围"),
            (r"保证金", "投标保证金条款", "商务风险", "high", "核对是否收取、金额和缴纳方式"),
            (r"签字盖章|加盖.{0,8}公章", "签章要求", "格式风险", "high", "逐项核对所需签章"),
            (r"★", "星号条款", "技术风险", "high", "逐条核对文件对星号的定义及响应材料"),
            (r"不接受联合体", "联合体限制", "资格废标风险", "medium", "核对投标主体是否符合条件"),
            (r"(?:至少|不少于).*业绩|业绩.*(?:至少|不少于)", "业绩证明", "资格废标风险", "medium", "核对业绩门槛及证明文件"),
            (r"国产化|信创|国产.{0,12}(?:适配|兼容)|(?:适配|兼容).{0,12}国产", "国产化适配", "技术风险", "medium", "核对具体适配范围和证明材料"),
            (r"等保", "等级保护条款", "合规风险", "medium", "核对文件所列等级和测评要求"),
            (r"数据安全|数据.{0,6}加密|加密(?:存储|传输)", "数据安全条款", "技术风险", "medium", "核对原文中的安全要求"),
            (r"PDF格式", "文件格式", "格式风险", "low", "核对提交格式和可读性"),
            (r"(?:建设周期|服务期限)[：:]", "交付期限", "商务风险", "low", "核对起算时间、里程碑及验收条件"),
        ]
        lines = text.splitlines()
        waiver = project_bond_waiver(context)
        for pattern, label, kind, severity, action in rules:
            if label == "投标保证金条款" and waiver:
                risks.append(self._waiver_note(waiver))
                continue
            match = next((line.strip() for line in lines if re.search(pattern, line)), None)
            if match:
                if label == "投标保证金条款" and re.search(r"免收|免缴|不收取|无需|不要求", match):
                    severity = "low"
                risks.append(RiskItem(risk=label, risk_type=kind, severity=severity, evidence=match, action=action))

        high_count = sum(1 for r in risks if r.severity == "high")
        medium_count = sum(1 for r in risks if r.severity == "medium")

        return AgentResult(
            agent=self.name,
            output=[r.model_dump() for r in risks],
            summary=f"识别{len(risks)}项风险，其中高风险{high_count}项、中风险{medium_count}项",
            references=["invalid_bid_risk_rules.md", "招标文件原文"]
        )

    @staticmethod
    def _waiver_note(waiver):
        quote, where = waiver
        return RiskItem(risk="投标保证金免收", risk_type="商务条款", severity="low",
                        evidence=quote, action=f"核对项目专条{('（' + where + '）') if where else ''}及最新补遗。")

    async def llm_run(self, context: AgentContext, llm_output: str) -> AgentResult:
        try:
            from backend.utils.json_parser import extract_json
            data = extract_json(llm_output)
            if not isinstance(data, list):
                if isinstance(data, dict):
                    for k, v in data.items():
                        if isinstance(v, list):
                            data = v
                            break
                if not isinstance(data, list):
                    raise ValueError("解析结果不是列表格式")
            
            risks = []
            for item in data:
                if not isinstance(item, dict):
                    continue
                risk_text = item.get("risk", item.get("风险描述", ""))
                if not risk_text:
                    continue
                risk_type = item.get("risk_type", item.get("风险类型", "其他风险"))
                severity = item.get("severity", item.get("严重程度", "medium")).lower()
                if severity not in {"high", "medium", "low"}:
                    severity = "medium"
                evidence = item.get("evidence", item.get("依据", "需人工确认"))
                if context.source_blocks and not context.contains_quote(evidence):
                    continue
                action = item.get("action", item.get("建议措施", "需人工确认"))
                
                risks.append(RiskItem(
                    risk=risk_text,
                    risk_type=risk_type,
                    severity=severity,
                    evidence=evidence,
                    action=action
                ))
                
            waiver = project_bond_waiver(context)
            if waiver and risks:
                risks = [r for r in risks if "投标保证金" not in r.risk + r.evidence]
                risks.append(self._waiver_note(waiver))
            if not risks:
                raise ValueError("未提取到任何有效的风险项")
                
            high_count = sum(1 for r in risks if r.severity == "high")
            medium_count = sum(1 for r in risks if r.severity == "medium")
            
            return AgentResult(
                agent=self.name,
                output=[r.model_dump() for r in risks],
                summary=f"识别{len(risks)}项风险（LLM），其中高风险{high_count}项、中风险{medium_count}项",
                references=["招标文件原文"]
            )
        except Exception as e:
            self.logger.warning("LLM 风险识别解析失败 (%s)，将退回到规则模式提取", type(e).__name__)
            return await self.rule_fallback(context)

    def _build_prompt(self, context: AgentContext) -> str:
        return f"""请从以下招标文件中识别所有废标风险和商务风险，标注风险类型、严重程度、证据和处理建议。

请返回 JSON 对象，risks 数组中每项包含 risk、risk_type、severity、evidence（逐字摘录原文）、action。

招标文件内容：
{context.model_text}"""

    def _build_system_prompt(self) -> str:
        return "你是投标风险识别专家。请识别废标风险、商务风险和技术风险，不确定内容标注'需人工确认'。不生成围标、串标、控标建议。"
