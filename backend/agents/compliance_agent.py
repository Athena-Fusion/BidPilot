"""ComplianceAgent - 合规审查Agent"""

from backend.agents.base_agent import BaseAgent, AgentContext, AgentResult
from backend.models.schemas import ComplianceResult, ComplianceIssue


class ComplianceAgent(BaseAgent):
    name = "ComplianceAgent"
    description = "合规审查Agent"

    async def mock_run(self, context: AgentContext) -> AgentResult:
        compliance = ComplianceResult()
        critical = []
        warnings = []
        for risk in context.risks:
            issue = ComplianceIssue(
                item=risk["risk"],
                status="待核验",
                severity=risk["severity"],
                suggestion=risk["action"],
            )
            if risk["severity"] == "high":
                critical.append(issue)
            elif risk["severity"] == "medium":
                warnings.append(issue)

        # 人工确认项
        manual_items = [
            "企业资质认证有效性需人工确认",
            "项目人员资质和社保需人工确认",
            "业绩合同关键页完整性需人工确认",
            "报价合理性需人工确认",
            "技术方案具体实现细节需人工确认",
        ]

        # 建议
        suggestions = [
            "建议制作投标文件检查清单，逐项核对",
            "建议提前准备全部资格证明文件原件",
            "建议技术方案逐条对照评分项和★号参数",
            "建议报价前参考同类项目中标价",
            "建议投标前进行内部评审",
        ]

        compliance.critical_issues = critical
        compliance.warnings = warnings
        compliance.manual_review_items = manual_items
        compliance.suggestions = suggestions

        compliance.pass_rate = "待人工核验"

        if len(critical) > 0:
            compliance.overall_status = "存在高风险，建议补充材料后复核"
        else:
            compliance.overall_status = "未发现明显高风险，仍需人工确认"

        compliance.disclaimer = (
            "本报告由 BidPilot 自动生成，仅用于投标准备辅助。"
            "招标文件解释、投标文件最终内容、报价和合规判断"
            "均需由投标负责人、法务或专业人员人工复核确认。"
        )

        return AgentResult(
            agent=self.name,
            output=compliance.model_dump(),
            summary=f"合规审查：{compliance.overall_status}，高风险待核验项{len(critical)}项，警告{len(warnings)}项",
            references=["compliance_checklist.md", "invalid_bid_risk_rules.md"],
        )

    async def llm_run(self, context: AgentContext, llm_output: str) -> AgentResult:
        try:
            from backend.utils.json_parser import extract_json

            data = extract_json(llm_output)


            def parse_issues(raw_list):
                issues = []
                if not isinstance(raw_list, list):
                    return issues
                for item in raw_list:
                    if not isinstance(item, dict):
                        continue
                    name = item.get("item", item.get("检查项", ""))
                    if not name:
                        continue
                    severity = item.get(
                        "severity", item.get("严重程度", "medium")
                    ).lower()
                    if severity not in {"high", "medium", "low"}:
                        severity = "medium"
                    suggestion = item.get("suggestion", item.get("处理建议", ""))

                    issues.append(
                        ComplianceIssue(
                            item=name,
                            status="待核验",
                            severity=severity,
                            suggestion=suggestion,
                        )
                    )
                return issues

            compliance = ComplianceResult(
                overall_status="待核验投标成稿及证明材料",
                pass_rate="待人工核验",
                critical_issues=parse_issues(data.get("critical_issues", [])),
                warnings=parse_issues(data.get("warnings", [])),
                manual_review_items=data.get("manual_review_items", []),
                suggestions=data.get("suggestions", []),
            )

            return AgentResult(
                agent=self.name,
                output=compliance.model_dump(),
                summary=f"合规审查（LLM）：{compliance.overall_status}，高风险待核验项{len(compliance.critical_issues)}项，警告{len(compliance.warnings)}项",
                references=["LLM合规审查"],
            )
        except Exception as e:
            self.logger.warning("LLM 合规审查解析失败 (%s)，将退回到规则模式提取", type(e).__name__)
            return await self.rule_fallback(context)

    def _build_prompt(self, context: AgentContext) -> str:
        return f"""请根据招标文件及生成结果进行合规审查：
{context.model_text}

请以 JSON 格式返回，包含字段：
- overall_status (合规状态描述)
- 当前仅有招标文件，合规状态应列为待核验
- critical_issues (致命合规问题数组，每个包含 item, status, severity, suggestion)
- warnings (中低风险警告数组，包含 item, status, severity, suggestion)
- manual_review_items (人工审核清单，字符串数组)
- suggestions (优化建议清单，字符串数组)"""

    def _build_system_prompt(self) -> str:
        return "你是投标合规审查专家。所有合规结论标注'辅助审查，需人工复核'。不声称替代人工审查。"
