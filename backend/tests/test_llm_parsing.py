"""测试各 Agent 在非 MOCK 模式下的 LLM 输出解析逻辑 (llm_run)"""

import json
import pytest
from backend.agents.base_agent import AgentContext
from backend.agents.tender_parser_agent import TenderParserAgent
from backend.agents.requirement_agent import RequirementAgent
from backend.agents.scoring_agent import ScoringAgent
from backend.agents.strategy_agent import StrategyAgent
from backend.agents.solution_agent import SolutionAgent
from backend.agents.business_agent import BusinessAgent
from backend.agents.response_table_agent import ResponseTableAgent
from backend.agents.compliance_agent import ComplianceAgent


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_tender_parser_agent_llm_run():
    agent = TenderParserAgent()
    context = AgentContext(
        tender_text="项目名称：智能网联测试平台\n采购人：交通运输局\n预算：500万元\n投标截止时间：2026年8月1日\n项目类型：智能交通"
    )
    llm_output = """
    ```json
    {
        "项目名称": "智能网联测试平台",
        "采购人": "交通运输局",
        "预算": "500万元",
        "截止时间": "2026年8月1日",
        "项目类型": "智能交通"
    }
    ```
    """
    result = await agent.llm_run(context, llm_output)
    assert result.output["project_name"] == "智能网联测试平台"
    assert result.output["buyer"] == "交通运输局"
    assert result.output["budget"] == "500万元"
    assert result.output["deadline"] == "2026年8月1日"
    assert result.output["project_type"] == "智能交通"


@pytest.mark.anyio
async def test_requirement_agent_llm_run():
    agent = RequirementAgent()
    context = AgentContext(tender_text="测试文本")
    llm_output = """
    [
        {"requirement": "具有信息系统集成一级资质", "type": "资质要求", "mandatory": true, "risk_level": "high", "suggestion": "确认资质证书"},
        {"requirement": "项目经理具有高级信息系统项目管理师证书", "type": "人员要求", "mandatory": "是", "risk_level": "medium", "suggestion": "核对项目经理证书"}
    ]
    """
    result = await agent.llm_run(context, llm_output)
    assert len(result.output) == 2
    assert result.output[0]["requirement"] == "具有信息系统集成一级资质"
    assert result.output[0]["mandatory"] is True
    assert result.output[0]["risk_level"] == "high"
    assert result.output[1]["mandatory"] is True
    assert result.output[1]["risk_level"] == "medium"


@pytest.mark.anyio
async def test_scoring_agent_llm_run():
    agent = ScoringAgent()
    context = AgentContext(
        tender_text="总分：100\n技术部分（50分）\n设备协议支持：满分15分。\n商务部分（30分）\n资质得分：最高5分。\n价格部分（20分）"
    )
    llm_output = """
    {
        "total_score": 100,
        "technical_score": 50,
        "business_score": 30,
        "price_score": 20,
        "items": [
            {"item": "设备协议支持", "score": 15, "weight": "高", "description": "支持Modbus等", "strategy": "重点编写协议接入"},
            {"item": "资质得分", "score": 5, "weight": "低", "description": "提供相关体系认证", "strategy": "按需提供证书"}
        ],
        "strategy_summary": "技术分占50分是关键"
    }
    """
    result = await agent.llm_run(context, llm_output)
    assert result.output["total_score"] == 100
    assert result.output["technical_score"] == 50
    assert len(result.output["items"]) == 2
    assert result.output["items"][0]["item"] == "设备协议支持"
    assert result.output["items"][0]["score"] == 15
    assert len(result.output["high_value_items"]) == 1


@pytest.mark.anyio
async def test_solution_agent_llm_run():
    agent = SolutionAgent()
    context = AgentContext(tender_text="测试文本")
    llm_output = """
# 顶层说明
这是大模型输出的方案前言。

## 1. 总体设计
这里是总体设计的详细内容，包含了系统物理架构。

## 2. 安全保障
这里是安全保障设计，我们需要确保数据加密。
    """
    result = await agent.llm_run(context, llm_output)
    assert len(result.output["sections"]) == 3
    assert result.output["sections"][0]["title"] == "项目背景与前言"
    assert result.output["sections"][1]["title"] == "1. 总体设计"
    assert "物理架构" in result.output["sections"][1]["content"]
    assert result.output["sections"][2]["title"] == "2. 安全保障"


@pytest.mark.anyio
async def test_llm_run_fallback_on_error():
    agent = TenderParserAgent()
    context = AgentContext(
        tender_text="项目名称：测试Fallback项目\n采购人：测试单位\n预算：300万元\n投标截止时间：2026-07-20"
    )
    # 破坏 JSON 格式，触发 fallback
    llm_output = "这是一个坏掉的输出，根本不是JSON！"
    result = await agent.llm_run(context, llm_output)
    # 检查是否降级使用了 mock_run (正则提取)
    assert result.output["project_name"] == "测试Fallback项目"
    assert result.output["buyer"] == "测试单位"
    assert result.output["budget"] == "300万元"


@pytest.mark.anyio
async def test_tender_alone_cannot_verify_supplier_claims():
    import json
    from backend.agents.report_agent import ReportAgent

    source = "付款方式：验收后支付合同款。\n技术要求：系统须提供离线检索。"
    ctx = AgentContext(tender_text=source)
    assertions = {
        "response": "我司已经完全响应",
        "deviation": "无偏离",
        "proof": "已出具附件999",
        "needs_review": False,
    }
    business = await BusinessAgent().llm_run(
        ctx,
        json.dumps(
            {
                "summary": "已满足全部条款",
                "items": [
                    {
                        "clause": "付款方式",
                        "requirement": "验收后支付合同款。",
                        **assertions,
                    },
                    {
                        "clause": "保险",
                        "requirement": "购买并提交全险保险单。",
                        **assertions,
                    },
                ],
            }
        ),
    )
    assert (
        len(business.output["items"]) == 1
        and business.output["items"][0]["needs_review"]
    )
    rows = await ResponseTableAgent().llm_run(
        ctx,
        json.dumps(
            {
                "technical_response": [
                    {"tender_requirement": "系统须提供离线检索。", **assertions},
                    {"tender_requirement": "系统须支持额外传感器", **assertions},
                ]
            }
        ),
    )
    [row] = rows.output["technical_response"]
    assert row["deviation"] == "需人工确认" and row["proof"] == "待提供证明材料"
    assert rows.output["technical_deviation"] == [row]
    audited = await ComplianceAgent().llm_run(
        ctx,
        json.dumps(
            {
                "overall_status": "全面通过",
                "pass_rate": "100%",
                "critical_issues": [
                    {"item": "核对投标函", "status": "已通过", "severity": "high"}
                ],
            }
        ),
    )
    assert audited.output["overall_status"] == "待核验投标成稿及证明材料"
    assert audited.output["critical_issues"][0]["status"] == "待核验"
    ctx.previous_outputs = {
        "response_tables": rows.output,
        "business_response": business.output,
        "compliance": audited.output,
    }
    reports = (await ReportAgent().mock_run(ctx)).output["files"]
    text = "\n".join(r["content"] for r in reports)
    assert "系统须提供离线检索" in text and "待提供证明材料" in text
    assert all(
        term not in text
        for term in ["已出具附件999", "全面通过", "我司已经完全响应", "无偏离"]
    )


@pytest.mark.anyio
async def test_invalid_provider_field_types_fall_back_before_reporting():
    import json
    from backend.models.schemas import StrategyResult, ComplianceResult

    context = AgentContext(tender_text="项目名称：公开采购")
    invalid_strategy = {
        "recommendation": "建议参与",
        "win_assessment": ["声明"],
        "score_strategy": ["条款"],
    }
    invalid_compliance = {"manual_review_items": [{"item": "检查盖章页"}]}
    strategy = await StrategyAgent().llm_run(context, json.dumps(invalid_strategy))
    compliance = await ComplianceAgent().llm_run(
        context, json.dumps(invalid_compliance)
    )
    assert strategy.used_fallback and compliance.used_fallback
    StrategyResult.model_validate(strategy.output)
    assert ComplianceResult.model_validate(compliance.output).pass_rate == "待人工核验"


@pytest.mark.anyio
async def test_numbered_qualification_list_precedes_model(monkeypatch):
    from backend.agents import base_agent

    monkeypatch.setattr(base_agent, "MOCK_MODE", False)

    async def unexpected(**kwargs):
        pytest.fail("编号资格清单应采用原文")

    monkeypatch.setattr(base_agent.llm_client, "chat", unexpected)
    ctx = AgentContext(
        tender_text="申请人的资格要求：\n1.须提供营业执照。\n2.须提供项目经理证书。"
    )
    ctx.source_blocks = [{"location": "第 2 页"}]
    result = await RequirementAgent().run(ctx)
    assert result.verified_source and [r["requirement"] for r in result.output] == [
        "须提供营业执照。",
        "须提供项目经理证书。",
    ]


@pytest.mark.anyio
async def test_missing_facts_stay_unknown_in_export():
    import json
    from backend.agents.report_agent import ReportAgent

    ctx = AgentContext(
        tender_text="深圳市公共资源交易网\n申请人的资格要求：\n1.须提交营业执照。"
    )
    ctx.source_blocks = [{"text": ctx.tender_text, "location": "第 4 页"}]
    info = await TenderParserAgent().llm_run(
        ctx,
        json.dumps(
            {
                "buyer": "深圳市公共资源交易网",
                "project_name": "深圳市公共资源交易网",
                "budget": "无",
            }
        ),
    )
    assert (
        info.used_fallback
        and info.output["buyer"] == info.output["budget"] == "需人工确认"
    )
    scores = await ScoringAgent().llm_run(
        ctx,
        json.dumps(
            {
                "technical_score": 10,
                "total_score": 100,
                "items": [{"item": "营业执照", "score": 10}],
                "strategy_summary": "所有指标均已达标",
            }
        ),
    )
    assert (
        scores.used_fallback
        and not scores.output["items"]
        and not scores.output["total_score"]
    )
    ctx.previous_outputs = {"basic_info": info.output, "scoring": scores.output}
    files = (await ReportAgent().mock_run(ctx)).output["files"]
    summary = files[0]["content"]
    assert "采购人：需人工确认" in summary and "分项分值待核对" in summary
    assert "技术10分" not in summary and "所有指标均已达标" not in summary


@pytest.mark.anyio
async def test_solution_page_labels_are_not_a_draft():
    ctx = AgentContext(tender_text="投标人须提供实施方案。")
    result = await SolutionAgent().llm_run(
        ctx, "概述\n## 专用条款\n### 第 1 页\n## 实施方案\n第 2 页"
    )
    assert result.used_fallback
    assert all(section["needs_review"] for section in result.output["sections"])


@pytest.mark.anyio
async def test_response_table_keeps_complete_starred_clause_and_source_limits():
    from backend.agents.business_agent import BusinessAgent
    from backend.agents.response_table_agent import ResponseTableAgent
    from backend.services.source_clauses import annotate_source_blocks

    lines = [
        "带“★”的条款详见需求书。", "2）★服务响应时间：", "工作日十分钟内到场；",
        "— 2 —", "非工作日三十分钟内到场。", "3）故障恢复时间：",
        "（二）付款方式：", "1.验收后支付", "合同金额的40%；",
        "2.2026 年完成交付后支付余款。", "（三）其他要求：", "★期满提供材料：",
        "（1）管理记录。", "（2）月度报告。", "补遗另行规定。",
    ]
    blocks = [{"text": t, "location": f"第 {i} 行", "page": 2 if i < 4 else 3} for i, t in enumerate(lines)]
    blocks[-1]["supplement"] = 1
    ctx = AgentContext(tender_text="\n".join(lines))
    ctx.source_blocks = annotate_source_blocks(blocks)
    assert blocks[1]["starred"]["continuations"] == [2, 4]
    rules = await ResponseTableAgent().mock_run(ctx)
    rows = rules.output["technical_response"]
    assert len(rows) == 2 and "三十分钟" in rows[0]["tender_requirement"]
    assert "月度报告" in rows[1]["tender_requirement"] and "补遗" not in rows[1]["tender_requirement"]
    model = await ResponseTableAgent().llm_run(ctx, json.dumps({"technical_response": [{"tender_requirement": lines[1]}]}))
    assert model.output["technical_response"] == rows
    business = await BusinessAgent().mock_run(ctx)
    [payment] = business.output["items"]
    assert "支付合同金额的40%" in payment["requirement"] and "支付余款" in payment["requirement"]
    assert "其他要求" not in payment["requirement"]


@pytest.mark.anyio
async def test_solution_reformatted_source_is_not_a_proposal():
    source = "投标人须提交营业执照以及法定代表人授权书。\n不得接受联合体参加本项目。"
    result = await SolutionAgent().llm_run(AgentContext(tender_text=source),
        "## 项目方案\n1. **投标人须提交营业执照以及法定代表人授权书。**\n不得接受联合体参加本项目。")
    assert result.used_fallback


@pytest.mark.anyio
async def test_project_bond_exemption_and_percentage_rubric():
    from backend.services.source_clauses import project_bond_waiver
    from backend.agents.risk_agent import RiskAgent

    lines = ["投标保证金应从基本账户转出。", "按相关规定，本项目不收取投标保证金。"]
    ctx = AgentContext(tender_id="upload_public", tender_text="\n".join(lines),
                       scoring={"score_breakdown": "技术60% + 商务40%", "items": [{"item": "技术方案"}]})
    ctx.source_blocks = [{"text": s, "location": f"第 {i + 1} 页"} for i, s in enumerate(lines)]
    assert (await TenderParserAgent().mock_run(ctx)).output["bid_bond"] == "本项目不收取投标保证金"
    [bond] = (await RiskAgent().mock_run(ctx)).output
    assert bond["severity"] == "low" and "第 2 页" in bond["action"]
    assert "技术60%" in (await StrategyAgent().mock_run(ctx)).output["win_assessment"]
    for conditional in ("若供应商符合条件，本项目不收取投标保证金。", "本项目免收投标保证金，但第二包除外。",
                        "本项目不收取投标保证金。\n本项目须缴纳投标保证金500元。"):
        assert project_bond_waiver(AgentContext(tender_text=conditional)) is None
