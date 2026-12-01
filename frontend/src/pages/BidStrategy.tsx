import { useEffect, useState } from 'react';
import { Banknote, Check, Copy, Info, Target, TrendingUp } from 'lucide-react';
import { checkedMaterials, storeCheckedMaterials, useAnalysisResult } from '../utils/storage';
import { stripIndex } from '../utils/text';
import EmptyState from '../components/EmptyState';
import ReportHeading from '../components/ReportHeading';

export default function BidStrategy() {
  const analysis = useAnalysisResult();
  const strategy = analysis?.strategy;
  const taskId = analysis?.task_id || '';
  const [checked, setChecked] = useState(() => checkedMaterials(taskId));
  const [saved, setSaved] = useState(true);
  const [copiedList, setCopiedList] = useState(false);

  useEffect(() => {
    setChecked(checkedMaterials(taskId));
    setSaved(true);
    setCopiedList(false);
  }, [taskId]);

  useEffect(() => {
    if (!copiedList) return;
    const timer = setTimeout(() => setCopiedList(false), 1500);
    return () => clearTimeout(timer);
  }, [copiedList]);

  const totalMaterials = strategy?.material_checklist.length ?? 0;
  const materialPercent = totalMaterials > 0 ? Math.round((checked.length / totalMaterials) * 100) : 0;
  const reject = strategy?.recommendation.includes('不建议');

  const copyChecklist = async () => {
    if (!strategy?.material_checklist.length) return;
    const lines = strategy.material_checklist.map(
      (item, i) => `- [${checked.includes(i) ? 'x' : ' '}] ${stripIndex(item)}`,
    );
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopiedList(true);
    } catch {
      setCopiedList(false);
    }
  };

  return (
    <div className="report-page">
      <ReportHeading title="投标策略" project={analysis} />
      {analysis && strategy ? (
        <>
          <div className="strategy-layout">
            <article className="strategy-main report-reading">
              <section className={`callout ${reject ? 'is-danger' : 'is-brand'}`}>
                <Target className="callout-icon" size={17} aria-hidden="true" />
                <div className="callout-body">
                  <h2 className="text-xs font-semibold uppercase tracking-wide opacity-80 mb-1">投标建议</h2>
                  <p className="font-semibold text-[15px] text-[#0A2540]">{strategy.recommendation}</p>
                  <p className="mt-1 text-sm">{strategy.management_summary}</p>
                </div>
              </section>

              <div className="panel strategy-pair-panel">
                <section className="strategy-pair-cell">
                  <h2 className="strategy-card-title">
                    <TrendingUp size={15} aria-hidden="true" />
                    <span>胜算评估</span>
                  </h2>
                  <p>{strategy.win_assessment}</p>
                </section>
                <section className="strategy-pair-cell">
                  <h2 className="strategy-card-title">
                    <Banknote size={15} aria-hidden="true" />
                    <span>报价建议</span>
                  </h2>
                  <p>{strategy.price_suggestion}</p>
                </section>
              </div>

              <section className="panel-flush">
                <div className="panel-head">
                  <h2>得分策略</h2>
                  <span className="badge badge-brand">{strategy.score_strategy.length} 项</span>
                </div>
                <div className="panel-body">
                  <ol className="strategy-steps">
                    {strategy.score_strategy.map((item, i) => (
                      <li key={i}>
                        <span>{item}</span>
                      </li>
                    ))}
                  </ol>
                </div>
              </section>
            </article>

            <section className="panel-flush strategy-materials" aria-labelledby="strategy-material-heading">
              <div className="panel-head">
                <h2 id="strategy-material-heading">材料准备清单</h2>
                <div className="card-head-meta">
                  <span className="badge badge-neutral" role="status">
                    已准备 {checked.length} / {totalMaterials} 项
                  </span>
                  {totalMaterials > 0 && (
                    <button type="button" className="btn-ghost-sm" onClick={copyChecklist}>
                      {copiedList ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                      <span>{copiedList ? '已复制' : '复制清单'}</span>
                    </button>
                  )}
                  {checked.length > 0 && (
                    <button
                      type="button"
                      className="btn-ghost-sm"
                      onClick={() => {
                        setChecked([]);
                        setSaved(storeCheckedMaterials(analysis.task_id, []));
                      }}
                    >
                      重置
                    </button>
                  )}
                </div>
              </div>
              <div className="panel-body pt-3">
                {checked.length > 0 && (
                  <div className="progress" aria-hidden="true">
                    <span style={{ width: `${materialPercent}%` }} />
                  </div>
                )}
                {!saved && (
                  <p className="report-note mt-2" role="alert">
                    当前浏览器无法保存勾选状态。
                  </p>
                )}
                <ul>
                  {strategy.material_checklist.map((item, i) => (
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
                            setSaved(storeCheckedMaterials(analysis.task_id, next));
                          }}
                        />
                        <span>{stripIndex(item)}</span>
                      </label>
                    </li>
                  ))}
                </ul>
              </div>
            </section>
          </div>
          <p className="report-note-inline">
            <Info size={14} aria-hidden="true" />
            <span>策略建议仅供参考，最终决策由投标负责人确认。</span>
          </p>
        </>
      ) : (
        <EmptyState
          variant="strategy"
          title="暂无投标策略"
          description="先完成招标分析，即可查看投标建议和材料清单。"
          highlights={[
            { title: '参与决策与胜算', desc: '评估技术权重与竞争空间' },
            { title: '限价与报价思路', desc: '结合预算限价梳理报价' },
            { title: '材料准备核对单', desc: '生成资质与证明核对清单' },
          ]}
        />
      )}
    </div>
  );
}
