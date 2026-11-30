"""StrategyAgent - 投标策略生成Agent"""
from backend.agents.base_agent import BaseAgent, AgentContext, AgentResult
from backend.models.schemas import StrategyResult


class StrategyAgent(BaseAgent):
    name = "StrategyAgent"
    description = "投标策略生成Agent"

    async def mock_run(self, context: AgentContext) -> AgentResult:
        text = context.tender_text
        risks = context.risks if context.risks else []
        scoring = context.scoring if context.scoring else {}
        strategy = StrategyResult()

        high_risks = [r for r in risks if isinstance(r, dict) and r.get("severity") == "high"]
        high_risk_count = len(high_risks)

        if high_risk_count <= 2:
            strategy.recommendation = "建议参与"
        elif high_risk_count <= 4:
            strategy.recommendation = "谨慎参与"
        else:
            strategy.recommendation = "不建议参与，除非补齐关键材料"

        tech_score = scoring.get("technical_score", 0) if isinstance(scoring, dict) else 0
        if tech_score >= 60:
            strategy.win_assessment = "技术分占比高，若技术方案扎实则有较好胜算。需重点关注高权重评分项和★号实质性要求。"
        elif tech_score >= 50:
            strategy.win_assessment = "技术分占比较高，技术方案质量是关键。同时需确保商务和价格分不落后。"
        else:
            strategy.win_assessment = "评分结构较为均衡，需全面提升各部分得分。"

        high_items = scoring.get("high_value_items", [])
        strategy.score_strategy = [
            f"为「{item['item']}」（{item['score']:g}{item.get('unit','分')}）准备逐项响应和证明材料。"
            for item in high_items
        ] or ["请核对评分表原文，再确定得分重点。"]
        if not scoring.get("items") and not any(scoring.get(key) for key in ("technical_score", "business_score", "price_score")):
            strategy.win_assessment = "评分依据不足，需补充评分标准后判断。"
            strategy.recommendation = "待补充材料后判断"
        elif context.tender_id.startswith("upload_"):
            breakdown = scoring.get("score_breakdown")
            rubric = f"原文评分构成为{breakdown}。" if breakdown else "已提取的评分细则见评分表。"
            strategy.win_assessment = rubric + "胜算需结合投标人的履约能力、证明材料和报价判断。"
            strategy.recommendation = "核对企业资格、成本及交付能力后决定"
        budget = context.basic_info.get("budget", "需人工确认")
        strategy.price_suggestion = f"文件所列预算为{budget}。请核对最高限价和报价口径，再结合成本测算报价。" if budget != "需人工确认" else "未识别到明确预算，请核对预算和最高限价后测算报价。"
        strategy.material_checklist = [r["requirement"] for r in context.requirements] or ["请核对资格条款及相关证明材料。"]
        strategy.management_summary = self._build_management_summary(text, strategy, high_risk_count)

        return AgentResult(
            agent=self.name,
            output=strategy.model_dump(),
            summary=f"策略建议：{strategy.recommendation}",
            references=["common_scoring_rules.md", "invalid_bid_risk_rules.md"]
        )

    def _build_management_summary(self, text: str, strategy: StrategyResult, high_risk_count: int) -> str:
        if "智慧园区" in text:
            pt = "智慧园区"
        elif "数据中台" in text:
            pt = "数据中台"
        elif "政务服务" in text:
            pt = "政务服务"
        else:
            pt = "信息化项目"
        return f"本项目为{pt}类政企信息化项目，建议{strategy.recommendation}。识别出{high_risk_count}项高风险项，需重点关注废标条款和★号实质性要求。所有结论仅作为投标辅助参考，最终决策需由投标负责人确认。"

    async def llm_run(self, context: AgentContext, llm_output: str) -> AgentResult:
        try:
            from backend.utils.json_parser import extract_json
            data = extract_json(llm_output)

            strategy = StrategyResult(
                recommendation=data.get("recommendation", data.get("投标建议", "")),
                win_assessment=data.get("win_assessment", data.get("胜算评估", "")),
                score_strategy=data.get("score_strategy", data.get("得分策略", [])),
                price_suggestion=data.get("price_suggestion", data.get("价格建议", "")),
                material_checklist=data.get("material_checklist", data.get("材料清单", [])),
                management_summary=data.get("management_summary", data.get("管理总结", "")),
            )

            # 校验关键字段
            if not strategy.recommendation or not strategy.score_strategy:
                raise ValueError("必填字段 recommendation 或 score_strategy 缺失")
            if context.tender_id.startswith("upload_"):
                baseline = (await self.mock_run(context)).output
                for field in ("recommendation", "win_assessment", "price_suggestion", "management_summary"):
                    setattr(strategy, field, baseline[field])
                
            return AgentResult(
                agent=self.name,
                output=strategy.model_dump(),
                summary=f"策略建议（LLM）：{strategy.recommendation}",
                references=["common_scoring_rules.md", "invalid_bid_risk_rules.md"]
            )
        except Exception as e:
            self.logger.warning("LLM 投标策略解析失败 (%s)，将退回到规则模式提取", type(e).__name__)
            return await self.rule_fallback(context)

    def _build_prompt(self, context: AgentContext) -> str:
        return f"""请根据招标文件分析结果生成投标策略建议：
{context.model_text}

请以 JSON 格式返回，包含字段：recommendation (建议参与/谨慎参与/不建议参与), win_assessment, score_strategy (字符串数组), price_suggestion, material_checklist (字符串数组), management_summary。"""

    def _build_system_prompt(self) -> str:
        return "你是投标策略专家。不生成围标、串标、控标或不正当竞争建议。所有建议仅作为辅助参考。"
