import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Link2, ChevronLeft, ChevronRight, Download, Info, ListChecks, Search } from 'lucide-react';
import { USE_STATIC_MOCK } from '../api/client';
import { createSheet, readSheet, projectList, remember, getBidDocument, SheetError } from '../api/worksheets';
import { getStoredAnalysisResult } from '../utils/storage';
import {
  compileClauses,
  emptyReview,
  reviewed,
  statuses,
  type Clause,
  type Review,
  type Worksheet,
} from '../utils/worksheet';
import { session } from '../api/session';
import ProjectControls from '../components/ProjectControls';
import ClauseEditor from '../components/ClauseEditor';
import './worksheet.css';

const message = (e: unknown) => (e instanceof Error ? e.message : '操作失败，请重试。');
const pageSize = 15;

function ProjectList() {
  const navigate = useNavigate();
  const result = getStoredAnalysisResult();
  const [recent, setRecent] = useState<Awaited<ReturnType<typeof projectList>>>([]);
  const [listState, setListState] = useState<'loading' | 'ready' | 'failed'>('loading');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    setListState('loading');
    setError('');
    projectList()
      .then(list => { if (active) { setRecent(list); setListState('ready'); } })
      .catch(e => { if (active) { setError(message(e)); setListState('failed'); } });
    return () => { active = false; };
  }, [attempt]);
  const existing = recent.find((s) => s.tender_id === result?.tender_id);
  const key = useRef('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function openCurrent() {
    if (!result || busy) return;
    if (existing) {
      navigate('/responses/' + existing.id);
      return;
    }
    setBusy(true);
    setError('');
    try {
      key.current ||= crypto.randomUUID();
      const sheet = await createSheet(result, key.current);
      remember(sheet);
      navigate('/responses/' + sheet.id);
    } catch (e) {
      setError(message(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="ws-page">
      <header className="page-head">
        <div>
          <h1>条款响应表</h1>
          <p className="page-sub">按招标原文逐条分派、核验并导出 Excel。</p>
        </div>
        {!session() && (
          <div className="ws-actions">
            <Link className="ws-button" to="/responses/demo-sample_001">
              打开智慧园区示例
            </Link>
          </div>
        )}
      </header>
      {result && (
        <section className="ws-project">
          <ListChecks size={22} />
          <div>
            <p>当前分析</p>
            <h2>{result.tender_name}</h2>
          </div>
          <button className="ws-button primary" onClick={openCurrent} disabled={busy || listState !== 'ready'}>
            {busy ? '正在读取原文件…' : existing ? '继续核验' : '创建响应表'}
          </button>
        </section>
      )}
      {error && (
        <p className="ws-error" role="alert">
          {error} {listState === 'failed' && <button onClick={() => setAttempt(n => n + 1)}>重新读取项目</button>}
        </p>
      )}
      {listState === 'loading' && <p className="ws-muted" role="status">正在读取项目…</p>}
      {recent.length > 0 && (
        <section className="ws-projects">
          <h2>已保存的项目</h2>
          {recent.map((s) => (
            <Link key={s.id} to={'/responses/' + s.id}>
              {s.title}
              <ChevronRight size={16} />
            </Link>
          ))}
        </section>
      )}
      {listState === 'ready' && !result && !recent.length && (
        <section className="ws-project">
          <ListChecks size={22} />
          <div>
            <h2>还没有响应表</h2>
            <p>先分析招标文件，再从分析结果创建响应表。</p>
          </div>
          <Link className="ws-button primary" to="/analysis">
            去招标分析
          </Link>
        </section>
      )}
      {!session() && (
        <p className="report-note-inline">
          <Info size={14} aria-hidden="true" />
          <span>示例修改仅保存在本浏览器。</span>
        </p>
      )}
    </div>
  );
}

function Project({ id }: { id: string }) {
  const [sheet, setSheet] = useState<Worksheet | null>(null);
  const [reload, setReload] = useState(0);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [query, setQuery] = useState('');
  const [selectedKind, setKind] = useState<string | null>(null);
  const [status, setStatus] = useState('');
  const [page, setPage] = useState(0);
  const [editing, setEditing] = useState<Clause | null>(null);
  const [panel, setPanel] = useState<'source' | 'review'>('source');
  const [accessDenied, setAccessDenied] = useState(false);
  function openRow(row: Clause, target: 'source' | 'review') {
    setPanel(target);
    setEditing(row);
  }
  function clearFilters() {
    setQuery(''); setKind(''); setStatus(''); setPage(0);
  }
  const [exporting, setExporting] = useState(false);
  useEffect(() => {
    let current = true;
    setError('');
    setAccessDenied(false);
    readSheet(id)
      .then((data) => {
        if (current) {
          setSheet(data);
          remember(data);
        }
      })
      .catch((e) => {
        if (current) {
          setError(message(e));
          if (e instanceof SheetError && [401, 403, 404].includes(e.status)) {
            setSheet(null); setEditing(null); setAccessDenied(true);
          }
        }
      });
    return () => {
      current = false;
    };
  }, [id, reload]);
  const clauses = useMemo(
    () => compileClauses(sheet?.blocks || [], sheet?.reviews),
    [sheet?.blocks, sheet?.reviews],
  );
  const hasChecklist = clauses.some((row) => row.check || sheet?.blocks[row.id].scored);
  const kind = selectedKind ?? (hasChecklist ? 'checklist' : '');
  const filterRows = (rows: Clause[], project: Worksheet) =>
    rows.filter((row) => {
      const review = project.reviews[row.id] || emptyReview;
      const data = reviewed(row, review);
      const score = project.blocks[row.id].scored;
      if (status && review.status !== status) return false;
      if (kind === 'checklist' && !(row.check || score)) return false;
      if (kind === 'unassigned' && review.owner) return false;
      if ((kind === 'qualification' || kind === 'conformity') && row.check !== kind) return false;
      if (kind in data && !data[kind as keyof typeof data]) return false;
      const term = query.trim().toLowerCase();
      return (
        !term ||
        [
          row.title,
          row.section,
          project.blocks[row.id].text,
          ...Object.values(data),
          review.owner,
          review.note,
        ]
          .join(' ')
          .toLowerCase()
          .includes(term)
      );
    });
  const filtered = sheet ? filterRows(clauses, sheet) : [];
  const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const currentPage = Math.min(page, pages - 1);
  async function download(selection = false) {
    setExporting(true);
    setError('');
    setNotice('');
    try {
      const latest = await readSheet(id);
      const { exportWorksheet } = await import('../utils/worksheetExcel');
      const all = compileClauses(latest.blocks, latest.reviews);
      const rows = selection ? filterRows(all, latest) : all;
      if (!rows.length) throw new Error('当前条件下没有可导出的条目。');
      const versions = new Set(
        rows.flatMap((row) => (latest.reviews[row.id]?.evidence || []).map((e) => e.revision)),
      );
      const documents = [];
      for (const version of versions) documents.push(await getBidDocument(latest.id, version));
      await exportWorksheet(latest, rows, documents, selection);
      setSheet(latest);
      setNotice(selection ? '已导出当前筛选的 ' + rows.length + ' 条及原文。' : '已导出全部条款及原文。');
    } catch (e) {
      setError(message(e));
    } finally {
      setExporting(false);
    }
  }
  function saved(review: Review) {
    if (!sheet || !editing) return;
    const id = editing.id;
    setSheet(current => current && ({ ...current, reviews: { ...current.reviews, [id]: review } }));
    setEditing(null);
    setNotice('核验记录已保存。');
  }
  return (
    <div className="ws-page">
      <Link className="ws-back" to="/responses">
        <ChevronLeft size={15} /> 响应表项目
      </Link>
      {!sheet && <h1>条款响应表</h1>}
      {error && (
        <div role="alert" className="ws-error">
          {error}{' '}
          {accessDenied && !session() && !USE_STATIC_MOCK && (
            <Link to="/workspace" state={{ from: '/responses/' + id }}>
              登录工作区
            </Link>
          )}{' '}
          <button onClick={() => setReload((i) => i + 1)}>重新读取</button>
        </div>
      )}
      {!sheet ? (
        !error && <p role="status">正在读取响应表…</p>
      ) : (
        <>
          <header className="ws-title">
            <div>
              <h1>{sheet.title}</h1>
              <p className="ws-muted">{sheet.filename}</p>
              <div className="ws-progress">
                <span>
                  全部原文条目 <b>{clauses.length}</b>
                </span>
                <span>
                  已核验 <b>{clauses.filter((r) => sheet.reviews[r.id]?.status === '已核验').length}</b>
                </span>
                <span>
                  待分派 <b>{clauses.filter((r) => !sheet.reviews[r.id]?.owner).length}</b>
                </span>
              </div>
            </div>
            <div className="ws-actions">
              {sheet.role && (
                <button
                  className="ws-button"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(window.location.href);
                      setNotice('项目链接已复制。获邀成员登录后可打开。');
                    } catch {
                      setNotice('可复制浏览器地址栏中的完整项目链接，分享给已添加的项目成员。');
                    }
                  }}
                >
                  <Link2 size={15} /> 复制项目链接
                </button>
              )}
              <button onClick={() => download()} disabled={exporting} className="ws-button primary">
                <Download size={16} />
                {exporting ? '正在导出…' : '导出 Excel'}
              </button>
            </div>
          </header>
          {sheet.role && <ProjectControls sheet={sheet} onChange={setSheet} />}

          {sheet.blocks.some((b) => b.method) && (
            <p className="ws-muted mb-3" role="status">
              原文含机器识别或需人工核对的页面。页码和识别方式已标在对应条款，可下载原件复核。
            </p>
          )}
          <div className="ws-tools">
            <label className="ws-search">
              <Search size={16} />
              <input
                aria-label="搜索条款或负责人"
                placeholder="搜索条款或负责人"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value);
                  setPage(0);
                }}
              />
            </label>
            <select
              aria-label="条款筛选"
              value={kind}
              onChange={(e) => {
                setKind(e.target.value);
                setPage(0);
              }}
            >
              <option value="">全部原文条目</option>
              {hasChecklist && <option value="checklist">资格、符合性与评分表</option>}
              <option value="qualification">资格审查</option>
              <option value="conformity">符合性审查</option>
              <option value="scoring">含评分点</option>
              <option value="rejection">含废标条件</option>
              <option value="materials">含所需材料</option>
              <option value="unassigned">待分派</option>
            </select>
            <select
              aria-label="核验状态筛选"
              value={status}
              onChange={(e) => {
                setStatus(e.target.value);
                setPage(0);
              }}
            >
              <option value="">全部状态</option>
              {statuses.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </div>
          <p role="status" className="ws-notice">
            {notice}
          </p>
          <p className="mb-2 text-xs text-slate-600">
            当前显示 {filtered.length} 条。空栏表示尚未提取或补录该项依据。{' '}
            {filtered.length > 0 && (kind || status || query.trim()) && (
              <button className="ws-text" disabled={exporting} onClick={() => download(true)}>
                导出当前筛选
              </button>
            )}
          </p>
          <div className="ws-table-wrap">
            <table className="ws-table">
              <thead>
                <tr>
                  <th>条款与原文</th>
                  <th>评分点及分值</th>
                  <th>废标条件</th>
                  <th>所需材料</th>
                  <th>分派与核验</th>
                </tr>
              </thead>
              <tbody>
                {filtered.slice(currentPage * pageSize, (currentPage + 1) * pageSize).map((row) => {
                  const review = sheet.reviews[row.id] || emptyReview;
                  const fields = reviewed(row, review);
                  return (
                    <tr key={row.id}>
                      <td>
                        <strong>{row.title}</strong>
                        {review.superseded_by != null && (
                          <p className="ws-muted">
                            已关联替代补遗 · {sheet.blocks[review.superseded_by]?.location}
                          </p>
                        )}
                        <button onClick={() => openRow(row, 'source')} className="ws-text">
                          {sheet.blocks[row.id].location} · 查看原文
                        </button>
                      </td>
                      <td data-label="评分点" data-empty={!fields.scoring}>{fields.scoring || '—'}</td>
                      <td data-label="废标条件" data-empty={!fields.rejection}>{fields.rejection || '—'}</td>
                      <td data-label="所需材料" data-empty={!fields.materials}>{fields.materials || '—'}</td>
                      <td className="ws-assignment">
                        <span>{review.owner || '未分派'}</span>
                        <button
                          className="ws-status"
                          data-status={review.status}
                          onClick={() => openRow(row, 'review')}
                          aria-label={(sheet.role === 'viewer' ? '查看核验 · ' : '编辑核验 · ') + row.title + ' · ' + review.status}
                        >
                          {review.status} <ChevronRight size={13} />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {!filtered.length && (
              <p className="ws-empty">
                {clauses.length ? <>没有符合筛选条件的条款。 <button className="ws-text" onClick={clearFilters}>清除全部筛选</button></> : '未找到可核验的正文条款。'}
              </p>
            )}
          </div>
          <footer className="ws-foot">
            <p>{sheet.role ? '项目成员可见 · 核验记录保存在工作区' : '样例项目 · 进度保存在本浏览器'}</p>
            <div>
              <button aria-label="上一页" disabled={!currentPage} onClick={() => setPage(currentPage - 1)}>
                <ChevronLeft size={16} />
              </button>
              <span>
                {currentPage + 1} / {pages} 页 · {filtered.length} 条
              </span>
              <button
                aria-label="下一页"
                disabled={currentPage + 1 >= pages}
                onClick={() => setPage(currentPage + 1)}
              >
                <ChevronRight size={16} />
              </button>
            </div>
          </footer>
          {editing && (
            <ClauseEditor sheet={sheet} row={editing} initialPanel={panel} onRefresh={setSheet} onClose={() => setEditing(null)} onSave={saved} />
          )}
        </>
      )}
    </div>
  );
}

export default function ResponseWorksheet() {
  const { id } = useParams();
  return id ? <Project key={id} id={id} /> : <ProjectList />;
}
