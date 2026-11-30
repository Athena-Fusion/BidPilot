import { useEffect, useMemo, useRef, useState } from 'react';
import { ChevronDown, ChevronUp, Download, X } from 'lucide-react';
import { downloadSource, readSheet, saveRow, SheetError } from '../api/worksheets';
import BidEvidence from './BidEvidence';
import {
  compileClauses,
  emptyReview,
  reconcileReview,
  reviewed,
  statuses,
  type Clause,
  type Review,
  type Worksheet,
} from '../utils/worksheet';

interface Props {
  sheet: Worksheet;
  row: Clause;
  onClose: () => void;
  onRefresh: (sheet: Worksheet) => void;
  initialPanel: 'source' | 'review';
  onSave: (review: Review) => void;
}

export default function ClauseEditor({ sheet, row, onClose, onSave, onRefresh, initialPanel }: Props) {
  const readOnly = sheet.role === 'viewer';
  const dialog = useRef<HTMLDialogElement>(null);
  const [base, setBase] = useState(sheet.reviews[row.id] || emptyReview);
  const [draft, setDraft] = useState(base);
  const [sourceId, setSourceId] = useState(row.id);
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState<Worksheet | null>(null);
  const [sourceRevision, setSourceRevision] = useState(sheet.supplements?.[0]?.revision || 0);
  const [panel, setPanel] = useState(initialPanel);
  const latestReview = conflict?.reviews[row.id] || emptyReview;
  const merged = conflict ? reconcileReview(base, draft, latestReview) : null;
  const [saving, setSaving] = useState(false);
  const block = sheet.blocks[sourceId];
  const fields = reviewed(row, draft);
  const replacements = useMemo(
    () =>
      sheet.supplements?.some((s) => s.start_block > row.id)
        ? compileClauses(sheet.blocks, sheet.reviews).filter(
            (r) => (sheet.blocks[r.id].supplement || 0) > (sheet.blocks[row.id].supplement || 0),
          )
        : [],
    [sheet, row.id],
  );
  const dirty = JSON.stringify(draft) !== JSON.stringify(base);

  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    return () => el.close();
  }, []);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  const close = () => {
    if (!saving && (!dirty || window.confirm('放弃尚未保存的修改？'))) onClose();
  };
  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (saving || conflict || readOnly) return;
    setSaving(true);
    setError('');
    try {
      onSave(
        await saveRow(sheet.id, row.id, {
          ...draft,
          owner: draft.owner.trim(),
          source_revision: sourceRevision,
        }),
      );
    } catch (err) {
      const reason = err instanceof SheetError && err.status === 412
        ? '招标补遗已更新。请对照新版原文，再确认本条的核验状态。'
        : err instanceof Error ? err.message : '保存失败，请重试。';
      setError(reason);
      if (err instanceof SheetError && (err.status === 409 || err.status === 412 ||
        (err.status === 422 && draft.status === '已核验' && !!draft.evidence?.length))) {
        try {
          const latest = await readSheet(sheet.id);
          if (err.status !== 422 || latest.documents?.[0]?.revision !== sheet.documents?.[0]?.revision)
            setConflict(latest);
        } catch {
          setError('存在同时修改，暂时无法读取最新记录。请稍后重试。');
        }
      }
    } finally {
      setSaving(false);
    }
  }
  function resume(keepEdits: boolean) {
    if (!conflict || !merged) return;
    const supplement = conflict.supplements?.[0];
    const revision = supplement?.revision || 0;
    const next = { ...(keepEdits ? merged.result : latestReview) };
    if (supplement && revision !== sourceRevision) {
      if (next.status === '已核验') next.status = '核验中';
      setSourceId(supplement.start_block);
      setPanel('source');
    }
    setDraft(next);
    setBase(latestReview);
    setSourceRevision(revision);
    onRefresh(conflict);
    setConflict(null);
    setError('');
  }
  const labels = { scoring: '评分点及分值', rejection: '废标条件', materials: '所需材料' } as const;
  return (
    <dialog
      className="clause-dialog"
      ref={dialog}
      aria-labelledby="clause-heading"
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
    >
      <header className="ws-dialog-head">
        <div>
          <h2 id="clause-heading">{readOnly ? '查看条款' : '核验条款'}</h2>
          <p title={row.title}>{row.title}</p>
        </div>
        <button aria-label="关闭核验窗口" onClick={close} disabled={saving}>
          <X size={20} />
        </button>
      </header>
      <div className="ws-dialog-tabs" aria-label="核验窗口内容">
        <button type="button" aria-controls="source-panel" aria-pressed={panel === 'source'} onClick={() => setPanel('source')}>原文定位</button>
        <button type="button" aria-controls="review-panel" aria-pressed={panel === 'review'} onClick={() => setPanel('review')}>核验记录</button>
      </div>
      <form onSubmit={save}>
        <div className="ws-dialog-grid" data-panel={panel}>
          <section id="source-panel" className="ws-source" aria-label="原文定位">
            <div className="ws-line">
              <h3>原文定位</h3>
              <button
                type="button"
                className="ws-text"
                onClick={() =>
                  downloadSource(sheet, block.supplement).catch(() => setError('原文件下载失败，请重试。'))
                }
              >
                <Download size={14} /> 原文件
              </button>
            </div>
            {row.section && <p className="ws-muted">{row.section}</p>}
            <p className="ws-source-file">{sheet.supplements?.find((s) => s.revision === block.supplement)?.filename || sheet.filename}</p>
            {draft.superseded_by != null && sheet.blocks[draft.superseded_by] && (
              <button type="button" className="ws-text" onClick={() => setSourceId(draft.superseded_by!)}>
                查看替代本条的补遗 · {sheet.blocks[draft.superseded_by].location}
              </button>
            )}
            {!!row.continuations?.length && <details className="ws-continuations">
              <summary>接续原文（{row.continuations.length} 段）</summary>
              {row.continuations.map((id) => (
              <button type="button" key={id} className="ws-text" onClick={() => setSourceId(id)}>
                查看接续原文 · {sheet.blocks[id].location}
              </button>
            ))}</details>}
            {row.rejectionSource !== undefined && (
              <button type="button" className="ws-text" onClick={() => setSourceId(row.rejectionSource!)}>
                查看关联的废标依据 · {sheet.blocks[row.rejectionSource].location}
              </button>
            )}
            <div className="ws-source-context">
              {sheet.blocks.slice(Math.max(0, sourceId - 1), sourceId + 2).map((b, i) => {
                const index = Math.max(0, sourceId - 1) + i;
                if ((b.supplement || 0) !== (block.supplement || 0)) return null;
                return (
                  <div className={index === sourceId ? 'ws-excerpt active' : 'ws-excerpt'} key={index}>
                    <strong>
                      {b.location}
                      {index === row.id ? ' · 本条依据' : ''}
                      {b.method === 'ocr' ? ' · 机器识别，请核对原件' : ''}
                    </strong>
                    <p>{b.cells && b.cells.join(' | ') === b.text
                      ? b.cells.map((cell, column) => cell.trim() && <span key={column} className="ws-source-cell">{' '}{cell}</span>)
                      : b.text}</p>
                  </div>
                );
              })}
            </div>
            <div className="ws-source-nav">
              <button
                type="button"
                aria-label="上一段原文"
                disabled={sourceId === 0}
                onClick={() => setSourceId(sourceId - 1)}
              >
                <ChevronUp size={16} />
              </button>
              <button type="button" onClick={() => setSourceId(row.id)} disabled={sourceId === row.id}>
                回到本条
              </button>
              <button
                type="button"
                aria-label="下一段原文"
                disabled={sourceId === sheet.blocks.length - 1}
                onClick={() => setSourceId(sourceId + 1)}
              >
                <ChevronDown size={16} />
              </button>
            </div>
            <span className="sr-only" role="status">
              {block.location}
            </span>
          </section>
          <fieldset id="review-panel" className="ws-edit" disabled={saving}>
            <fieldset disabled={readOnly}>
              <div className="ws-edit-pair">
                <label>
                  负责人
                  <input
                    list={sheet.members ? 'project-responsibles' : undefined}
                    maxLength={120}
                    placeholder="填写姓名"
                    value={draft.owner}
                    onChange={(e) => setDraft({ ...draft, owner: e.target.value })}
                  />
                </label>
                {sheet.members && (
                  <datalist id="project-responsibles">
                    {sheet.members.map((m) => (
                      <option key={m.name} value={m.name} />
                    ))}
                  </datalist>
                )}
                <label>
                  核验状态
                  <select
                    aria-label="核验状态"
                    value={draft.status}
                    onChange={(e) => setDraft({ ...draft, status: e.target.value as Review['status'] })}
                  >
                    {statuses.map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                </label>
              </div>
              {(Object.keys(labels) as (keyof typeof labels)[]).map((key) => (
                <label key={key}>
                  {labels[key]}
                  <textarea
                    aria-label={labels[key]}
                    rows={2}
                    maxLength={8000}
                    value={fields[key]}
                    placeholder="未识别，可对照原文补充"
                    onChange={(e) =>
                      setDraft({ ...draft, [key]: e.target.value === row[key] ? null : e.target.value })
                    }
                  />
                </label>
              ))}
              <label>
                核验备注
                <textarea
                  aria-label="核验备注"
                  rows={2}
                  maxLength={4000}
                  value={draft.note}
                  placeholder="记录证据、缺件或复核意见"
                  onChange={(e) => setDraft({ ...draft, note: e.target.value })}
                />
              </label>
              {sheet.supplements?.some((s) => s.start_block > row.id) && (
                <label>
                  替代本条的补遗
                  <select
                    value={draft.superseded_by ?? ''}
                    onChange={(e) =>
                      setDraft({ ...draft, superseded_by: e.target.value ? Number(e.target.value) : null })
                    }
                  >
                    <option value="">原条款仍适用</option>
                    {replacements.map((r) => (
                      <option key={r.id} value={r.id}>
                        {sheet.blocks[r.id].location} · {r.title.slice(0, 60)}
                      </option>
                    ))}
                  </select>
                </label>
              )}
            </fieldset>
            {sheet.role && (
              <BidEvidence
                clue={row.title + ' ' + fields.materials}
                sheet={sheet}
                review={draft}
                readOnly={readOnly}
                onChange={setDraft}
              />
            )}
          </fieldset>
        </div>
        <div className="ws-dialog-feedback" aria-live="polite">
          {error && <p className="ws-error" role="alert">{error}</p>}
          {conflict && merged && <div className="ws-conflict">
            <p>最新记录：{latestReview.owner || '未分派'} · {latestReview.status}。你的修改仍保留在窗口内。</p>
            {merged.overlapping.map(({ key, label, mine, theirs }) => {
              function describe(value: typeof mine) {
                if (Array.isArray(value)) return value.map(ref => 'V' + ref.revision + ' · 第 ' + (ref.block + 1) + ' 段').join('、') || '未关联';
                if (key === 'superseded_by' && typeof value === 'number') return conflict?.blocks[value]?.location || '位置不可用';
                return String(value ?? '') || '空白';
              }
              return <div key={key} className="ws-conflict-field"><strong>{label} · 双方均有修改</strong>
                <p>已保存：{describe(theirs)}</p><p>我填写的：{describe(mine)}</p></div>;
            })}
            <div className="ws-actions">
              <button type="button" onClick={() => resume(true)}>保留我的修改并对照新版</button>
              <button type="button" onClick={() => resume(false)}>使用最新记录</button>
            </div>
          </div>}
        </div>
        <footer className="ws-dialog-foot">
          <span>{readOnly ? '只读权限' : dirty ? '有未保存的修改' : '与保存记录一致'}</span>
          <button type="button" className="ws-button" disabled={saving} onClick={close}>
            关闭
          </button>
          {!readOnly && (
            <button className="ws-button primary" disabled={saving || !!conflict || !dirty}>
              {saving ? '正在保存…' : '保存核验'}
            </button>
          )}
        </footer>
      </form>
    </dialog>
  );
}
