import { useEffect, useState } from 'react';
import { Info } from 'lucide-react';
import { checkedCompliance, storeCheckedCompliance, useAnalysisResult } from '../utils/storage';
import EmptyState from '../components/EmptyState';
import ReportHeading from '../components/ReportHeading';

export default function ComplianceReview() {
  const analysis = useAnalysisResult();
  const compliance = analysis?.compliance;
  const taskId = analysis?.task_id || '';
  const [checked, setChecked] = useState<number[]>(() => checkedCompliance(taskId));
  const [saved, setSaved] = useState(true);

  useEffect(() => {
    setChecked(checkedCompliance(taskId));
    setSaved(true);
  }, [taskId]);

  const rateNum = compliance ? parseFloat(compliance.pass_rate) : NaN;
  const showRateBar = Number.isFinite(rateNum) && rateNum >= 0 && rateNum <= 100;
  const totalManual = compliance?.manual_review_items.length ?? 0;
  const manualPercent = totalManual > 0 ? Math.round((checked.length / totalManual) * 100) : 0;

  return (
    <div className="report-page">
      <ReportHeading title="合规审查" project={analysis} />
      {compliance ? (
        <>
          <section className="metric-strip metric-strip-bordered compliance-strip" aria-label="合规概览">
            <div className="metric-cell">
              <span className="metric-label">总体状态</span>
              <div>
                <span className={`badge ${compliance.critical_issues.length ? 'badge-high' : 'badge-low'}`}>
                  {compliance.overall_status}
                </span>
              </div>
            </div>

            <div className="metric-cell compliance-rate-cell">
              <span className="metric-label">{showRateBar ? '通过率' : '核验结论'}</span>
              <span className={`metric-value${showRateBar ? '' : ' metric-value-text'}`}>{compliance.pass_rate}</span>
              {showRateBar && (
                <div className="progress" aria-hidden="true">
                  <span style={{ width: `${rateNum}%` }} />
                </div>
              )}
            </div>

            <div className="metric-cell is-danger">
              <span className="metric-label"><i className="metric-dot" aria-hidden="true" />高风险待核验</span>
              <span className="metric-value">{compliance.critical_issues.length}</span>
            </div>

            <div className="metric-cell is-warning">
              <span className="metric-label"><i className="metric-dot" aria-hidden="true" />警告</span>
              <span className="metric-value">{compliance.warnings.length}</span>
            </div>

            <div className="metric-cell is-brand">
              <span className="metric-label"><i className="metric-dot" aria-hidden="true" />待人工确认</span>
              <span className="metric-value">{Math.max(0, totalManual - checked.length)}</span>
            </div>
          </section>

          {[
            { title: '高风险待核验项', issues: compliance.critical_issues, rowCls: 'is-danger', badgeCls: 'badge-high' },
            { title: '警告', issues: compliance.warnings, rowCls: 'is-warning', badgeCls: 'badge-medium' },
          ].map(
            ({ title, issues, rowCls, badgeCls }) =>
              issues.length > 0 && (
                <section className="panel-flush report-section" key={title}>
                  <div className="panel-head">
                    <h2>{title}</h2>
                    <span className={`badge ${badgeCls}`}>{issues.length} 项</span>
                  </div>
                  <dl className="compliance-ledger">
                    {issues.map((issue, i) => (
                      <div key={i} className={`compliance-ledger-row ${rowCls}`}>
                        <dt>{issue.item}</dt>
                        <dd>{issue.suggestion}</dd>
                      </div>
                    ))}
                  </dl>
                </section>
              ),
          )}

          {(totalManual > 0 || compliance.suggestions.length > 0) && (
            <div className="compliance-columns">
              {totalManual > 0 && (
                <section className="panel-flush">
                  <div className="panel-head">
                    <h2>待人工确认项</h2>
                    <div className="card-head-meta">
                      <span className="badge badge-neutral" role="status">
                        已确认 {checked.length} / {totalManual} 项
                      </span>
                      {checked.length > 0 && (
                        <button
                          type="button"
                          className="btn-ghost-sm"
                          onClick={() => {
                            setChecked([]);
                            setSaved(storeCheckedCompliance(taskId, []));
                          }}
                        >
                          重置
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="panel-body">
                    {checked.length > 0 && (
                      <div className="progress mb-3" aria-hidden="true">
                        <span style={{ width: `${manualPercent}%` }} />
                      </div>
                    )}
                    {!saved && (
                      <p className="report-note mb-2" role="alert">
                        当前浏览器无法保存勾选状态。
                      </p>
                    )}
                    <ul className="compliance-checklist">
                      {compliance.manual_review_items.map((item, i) => (
                        <li key={i}>
                          <label>
                            <input
                              type="checkbox"
                              checked={checked.includes(i)}
                              onChange={(e) => {
                                const next = e.target.checked
                                  ? [...checked, i]
                                  : checked.filter((existing) => existing !== i);
                                setChecked(next);
                                setSaved(storeCheckedCompliance(taskId, next));
                              }}
                            />
                            <span>{item}</span>
                          </label>
                        </li>
                      ))}
                    </ul>
                  </div>
                </section>
              )}

              {compliance.suggestions.length > 0 && (
                <section className="panel-flush">
                  <div className="panel-head">
                    <h2>修改建议</h2>
                    <span className="badge badge-brand">{compliance.suggestions.length} 条</span>
                  </div>
                  <div className="panel-body">
                    <ol className="strategy-steps">
                      {compliance.suggestions.map((item, i) => (
                        <li key={i}>
                          <span>{item}</span>
                        </li>
                      ))}
                    </ol>
                  </div>
                </section>
              )}
            </div>
          )}

          <p className="report-note-inline">
            <Info size={14} aria-hidden="true" />
            <span>{compliance.disclaimer}</span>
          </p>
        </>
      ) : (
        <EmptyState
          variant="compliance"
          title="暂无合规审查"
          description="先完成招标分析，即可查看需要人工核验的问题。"
          highlights={[
            { title: '高风险致命项', desc: '聚焦必须闭环的废标项' },
            { title: '警告与修改建议', desc: '提供对应条款整改方向' },
            { title: '人工复核清单', desc: '汇总负责人终审确认项' },
          ]}
        />
      )}
    </div>
  );
}
