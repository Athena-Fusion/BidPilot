import React, { useState } from 'react';
import { Info } from 'lucide-react';
import type { RiskItem } from '../types';
import RiskTable from '../components/RiskTable';
import { getStoredAnalysisResult } from '../utils/storage';
import EmptyState from '../components/EmptyState';
import ReportHeading from '../components/ReportHeading';

interface RiskReviewProps {
  risks?: RiskItem[];
}

export default function RiskReview({ risks = [] }: RiskReviewProps) {
  const [filter, setFilter] = useState<string>('all');

  // 从 sessionStorage 恢复分析结果
  const storedResult = getStoredAnalysisResult();
  const resultRisks: RiskItem[] = risks.length > 0 ? risks : storedResult?.risks || [];
  const filtered = filter === 'all' ? resultRisks : resultRisks.filter((r) => r.severity === filter);

  const highCount = resultRisks.filter((r) => r.severity === 'high').length;
  const medCount = resultRisks.filter((r) => r.severity === 'medium').length;
  const lowCount = resultRisks.filter((r) => r.severity === 'low').length;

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
          {filtered.length ? (
            <div className="panel-flush">
              <RiskTable risks={filtered} />
            </div>
          ) : (
            <div className="panel">
              <p role="status" className="text-sm text-[#697386]">
                当前等级没有风险项。{' '}
                <button className="ws-text" onClick={() => setFilter('all')}>
                  查看全部风险
                </button>
              </p>
            </div>
          )}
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
