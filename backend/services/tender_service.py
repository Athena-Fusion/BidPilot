"""TenderService - 招标分析编排服务"""

import time
import uuid
import logging
from backend.agents.base_agent import AgentContext, MODEL_TEXT_LIMIT, llm_client
from backend.services.model_source import prepare_source
from backend.services.source_clauses import annotate_source_blocks
from backend.models.schemas import AgentTrace
from backend.agents.tender_parser_agent import TenderParserAgent
from backend.agents.requirement_agent import RequirementAgent
from backend.agents.scoring_agent import ScoringAgent
from backend.agents.risk_agent import RiskAgent
from backend.agents.strategy_agent import StrategyAgent
from backend.agents.solution_agent import SolutionAgent
from backend.agents.business_agent import BusinessAgent
from backend.agents.response_table_agent import ResponseTableAgent
from backend.agents.compliance_agent import ComplianceAgent
from backend.agents.report_agent import ReportAgent
from backend.services.document_loader import DocumentLoader, DocumentReadError
from backend.services.knowledge_service import KnowledgeService
from backend.services.export_service import ExportService
from backend.models.schemas import AnalysisResult
from backend.config import MOCK_MODE

logger = logging.getLogger(__name__)


class TenderService:
    """招标分析编排核心服务"""

    def __init__(self):
        self.parser = TenderParserAgent()
        self.requirement = RequirementAgent()
        self.scoring = ScoringAgent()
        self.risk = RiskAgent()
        self.strategy = StrategyAgent()
        self.solution = SolutionAgent()
        self.business = BusinessAgent()
        self.response_table = ResponseTableAgent()
        self.compliance = ComplianceAgent()
        self.report = ReportAgent()

    async def analyze(
        self,
        tender_id: str,
        tender_text: str = "",
        persist_reports: bool = True,
        blocks=None,
        local_only: bool = False,
    ) -> AnalysisResult:
        """执行完整分析流程"""
        task_id = f"analysis_{uuid.uuid4().hex}"
        trace = []
        previous_outputs = {}

        # 1. 加载招标文件
        if not tender_text:
            tender_text = await DocumentLoader.load_from_sample(tender_id)
        if not tender_text.strip():
            raise DocumentReadError("未提取到可分析的正文。")

        # 2. 知识库检索
        knowledge_refs = await KnowledgeService.search(tender_text)

        ctx = AgentContext(
            tender_id=tender_id,
            tender_text=tender_text,
            knowledge_refs=[ref.model_dump() for ref in knowledge_refs],
        )
        if blocks:
            ctx.source_blocks = annotate_source_blocks(
                [b.model_dump(exclude_none=True) for b in blocks]
            )
        ctx.local_only = local_only
        if not (MOCK_MODE or local_only):
            await prepare_source(ctx, llm_client.chat, MODEL_TEXT_LIMIT)
        elif local_only:
            ctx.source_note = "本次分析在工作区内使用规则处理。"
        ctx.previous_outputs = previous_outputs
        steps = [
            ("basic_info", self.parser),
            ("requirements", self.requirement),
            ("scoring", self.scoring),
            ("risks", self.risk),
            ("strategy", self.strategy),
            ("solution", self.solution),
            ("business_response", self.business),
            ("response_tables", self.response_table),
            ("compliance", self.compliance),
            ("reports", self.report),
        ]
        mode = "mock" if MOCK_MODE or local_only else "llm"
        fallbacks = 0
        from_original = 0
        for field, agent in steps:
            started = time.monotonic()
            if field == "reports":
                model_steps = sum(step.uses_model for _, step in steps)
                if fallbacks:
                    mode = (
                        "mock" if fallbacks + from_original == model_steps else "mixed"
                    )
                elif from_original and not (MOCK_MODE or local_only):
                    mode = "mixed"
                previous_outputs["mode"] = mode
                previous_outputs["source_note"] = ctx.source_note
            result = await agent.run(ctx)
            previous_outputs[field] = result.output
            if field in {"basic_info", "requirements", "scoring", "risks"}:
                setattr(ctx, field, result.output)
            fallbacks += int(result.used_fallback)
            from_original += int(result.verified_source)
            trace.append(
                AgentTrace(
                    agent=agent.name,
                    status="fallback" if result.used_fallback else "completed",
                    summary=result.summary,
                    references=result.references,
                    duration_ms=round((time.monotonic() - started) * 1000),
                )
            )

        analysis = AnalysisResult(
            task_id=task_id,
            tender_id=tender_id,
            tender_name=ctx.basic_info["project_name"],
            agent_trace=trace,
            knowledge_refs=knowledge_refs,
            **previous_outputs,
        )
        # 导出报告
        try:
            if persist_reports:
                await ExportService.export_reports(
                    task_id, analysis.reports.model_dump()
                )
        except OSError:
            logger.exception("无法保存报告到输出目录")
        return analysis


# 全局服务实例
tender_service = TenderService()
