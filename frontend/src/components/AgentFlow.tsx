import { Loader2 } from 'lucide-react';
import type { AgentTrace } from '../types';

interface AgentFlowProps {
  traces: AgentTrace[];
  running?: boolean;
  embedded?: boolean;
}

const AGENT_LABELS: Record<string, string> = {
  TenderParserAgent: '招标解析',
  RequirementAgent: '资格提取',
  ScoringAgent: '评分分析',
  RiskAgent: '风险识别',
  StrategyAgent: '策略生成',
  SolutionAgent: '方案生成',
  BusinessAgent: '商务响应',
  ResponseTableAgent: '响应表生成',
  ComplianceAgent: '合规审查',
  ReportAgent: '报告生成',
};

export default function AgentFlow({ traces, running = false, embedded = false }: AgentFlowProps) {
  if (running) {
    return (
      <section className="panel agent-loading-card">
        <div className="agent-loading-head">
          <Loader2 size={16} className="animate-spin text-brand-600" aria-hidden="true" />
          <p role="status">正在处理招标文件，完成后将显示分析结果。</p>
        </div>
        <div className="agent-loading-steps" aria-hidden="true">
          {Object.entries(AGENT_LABELS).map(([key, label]) => (
            <span key={key} className="agent-loading-chip">{label}</span>
          ))}
        </div>
      </section>
    );
  }
  if (!traces.length) return null;

  const table = (
    <table className="analysis-trace-table">
      <tbody>
        {traces.map((trace) => (
          <tr key={trace.agent}>
            <td>{AGENT_LABELS[trace.agent] || trace.agent}</td>
            <td>{trace.summary}</td>
            <td>
              {trace.status === 'fallback' && <span className="badge badge-medium mr-2">已回退</span>}
              {trace.duration_ms} ms
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  if (embedded) return table;

  return (
    <details className="panel-flush analysis-trace">
      <summary>
        <span>分析记录（{traces.length} 步）</span>
      </summary>
      {table}
    </details>
  );
}
