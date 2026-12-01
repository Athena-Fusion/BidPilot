import { useState } from 'react';
import { ChevronsDownUp, ChevronsUpDown, Download, Info, Search, X } from 'lucide-react';
import type { RiskItem } from '../types';
import RiskTable from '../components/RiskTable';
import { useAnalysisResult } from '../utils/storage';
import EmptyState from '../components/EmptyState';
import ReportHeading from '../components/ReportHeading';
import { downloadBlob } from '../api/worksheets';

interface RiskReviewProps {
  risks?: RiskItem[];
}

const severityLabel: Record<string, string> = {
  high: '高风险',
  medium: '中风险',
  low: '低风险',
};

export default function RiskReview({ risks = [] }: RiskReviewProps) {
  const [filter, setFilter] = useState<string>('all');
  const [query, setQuery] = useState('');
  const [expandAll, setExpandAll] = useState(false);

  const storedResult = useAnalysisResult();
  const resultRisks: RiskItem[] = risks.length > 0 ? risks : storedResult?.risks || [];
  const trimmed = query.trim().toLowerCase();
  const filtered = resultRisks.filter((r) => {
    if (filter !== 'all' && r.severity !== filter) return false;
    if (!trimmed) return true;
    return [r.risk, r.risk_type, r.action, r.evidence].some((v) =>
      String(v || '').toLowerCase().includes(trimmed),
    );
  });

  const highCount = resultRisks.filter((r) => r.severity === 'high').length;
  const medCount = resultRisks.filter((r) => r.severity === 'medium').length;
  const lowCount = resultRisks.filter((r) => r.severity === 'low').length;
  const hasEvidence = filtered.some((r) => !!r.evidence);

  const exportMarkdown = () => {
    const title = storedResult?.tender_name || '投标项目';
    const lines = [
      `# 风险核验清单 - ${title}`,
      '',
      `共 ${filtered.length} 项`,
      '',
      ...filtered.map((r, i) => {
        const level = severityLabel[r.severity] || '中风险';
        const evidence = r.evidence ? `\n  - 依据：${r.evidence.replace(/\n+/g, ' ')}` : '';
        return `- [ ] ${i + 1}. **【${level} · ${r.risk_type || '其他'}】${r.risk}**\n  - 建议：${r.action}${evidence}`;
      }),
      '',
    ];
    downloadBlob(
      new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' }),
      `${title}-风险清单.md`,
    );
  };

  return (
    <div className="report-page">
      <ReportHeading title="风险审查" project={storedResult} />

      {resultRisks.length > 0 && (
        <div role="group" aria-label="按风险等级筛选" className="metric-strip metric-strip-bordered risk-filters-strip">
          <button
            type="button"
            aria-pressed={filter === 'all'}
            aria-label={`全部（${resultRisks.length}）`}
            onClick={() => setFilter('all')}
            className="metric-cell is-brand risk-filter-cell"
          >
            <span className="metric-label"><i className="metric-dot" aria-hidden="true" />全部风险</span>
            <span className="metric-value">{resultRisks.length}</span>
          </button>

          <button
            type="button"
            aria-pressed={filter === 'high'}
            aria-label={`高风险（${highCount}）`}
            onClick={() => setFilter('high')}
            className="metric-cell is-danger risk-filter-cell"
          >
            <span className="metric-label"><i className="metric-dot" aria-hidden="true" />高风险</span>
            <span className="metric-value">{highCount}</span>
          </button>

          <button
            type="button"
            aria-pressed={filter === 'medium'}
            aria-label={`中风险（${medCount}）`}
            onClick={() => setFilter('medium')}
            className="metric-cell is-warning risk-filter-cell"
          >
            <span className="metric-label"><i className="metric-dot" aria-hidden="true" />中风险</span>
            <span className="metric-value">{medCount}</span>
          </button>

          <button
            type="button"
            aria-pressed={filter === 'low'}
            aria-label={`低风险（${lowCount}）`}
            onClick={() => setFilter('low')}
            className="metric-cell is-success risk-filter-cell"
          >
            <span className="metric-label"><i className="metric-dot" aria-hidden="true" />低风险</span>
            <span className="metric-value">{lowCount}</span>
          </button>
        </div>
      )}

      {resultRisks.length > 0 ? (
        <div className="risk-results">
          <div className="panel-flush">
            <div className="panel-head risk-toolbar">
              <div className="risk-search">
                <Search size={14} className="risk-search-icon" aria-hidden="true" />
                <input
                  type="search"
                  aria-label="搜索风险项"
                  placeholder="搜索风险项、类型或处理建议…"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
                {query && (
                  <button
                    type="button"
                    aria-label="清空搜索"
                    className="risk-search-clear"
                    onClick={() => setQuery('')}
                  >
                    <X size={13} aria-hidden="true" />
                  </button>
                )}
              </div>
              <div className="card-head-meta">
                {hasEvidence && (
                  <button
                    type="button"
                    className="btn-ghost-sm"
                    onClick={() => setExpandAll((prev) => !prev)}
                  >
                    {expandAll ? <ChevronsDownUp size={13} aria-hidden="true" /> : <ChevronsUpDown size={13} aria-hidden="true" />}
                    <span>{expandAll ? '收起全部依据' : '展开全部依据'}</span>
                  </button>
                )}
                {filtered.length > 0 && (
                  <button type="button" className="btn-ghost-sm" onClick={exportMarkdown}>
                    <Download size={13} aria-hidden="true" />
                    <span>导出风险清单</span>
                  </button>
                )}
              </div>
            </div>
            {filtered.length ? (
              <RiskTable risks={filtered} expandAll={expandAll} />
            ) : (
              <div className="p-5">
                <p role="status" className="text-sm text-[#697386]">
                  当前筛选条件下没有匹配的风险项。{' '}
                  <button
                    type="button"
                    className="ws-text"
                    onClick={() => {
                      setFilter('all');
                      setQuery('');
                    }}
                  >
                    重置筛选
                  </button>
                </p>
              </div>
            )}
          </div>
        </div>
      ) : storedResult ? (
        <div className="panel">
          <p className="report-note">本次分析未提取到风险项，请结合原文复核。</p>
        </div>
      ) : (
        <EmptyState
          variant="risk"
          title="暂无风险清单"
          description="完成招标分析后，将在这里展示废标风险、商务风险和技术风险。"
          highlights={[
            { title: '废标红线识别', desc: '排查限价与星号实质条款' },
            { title: '资格业绩缺口', desc: '定位资质与业绩硬性门槛' },
            { title: '签章格式核验', desc: '核对保证金与签章规范' },
          ]}
        />
      )}

      {(resultRisks.length > 0 || storedResult) && (
        <p className="report-note-inline">
          <Info size={14} aria-hidden="true" />
          <span>风险识别为辅助审查，需人工复核确认。</span>
        </p>
      )}
    </div>
  );
}
