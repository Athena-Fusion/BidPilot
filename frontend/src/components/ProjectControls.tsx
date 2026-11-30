import { useEffect, useRef, useState } from 'react';
import {
  auditTrail,
  downloadBid,
  manageMember,
  readSheet,
  removeMember,
  uploadBid,
  importJobs,
  type AuditEvent,
} from '../api/worksheets';
import type { Role, Worksheet } from '../utils/worksheet';

const roles = { owner: '所有者', editor: '可编辑', viewer: '只读' };
const describe = (e: unknown) => (e instanceof Error ? e.message : '操作失败，请重试。');

export default function ProjectControls({
  sheet,
  onChange,
}: {
  sheet: Worksheet;
  onChange: (s: Worksheet) => void;
}) {
  const [open, setOpen] = useState('');
  const [name, setName] = useState('');
  const [role, setRole] = useState<Role>('viewer');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const [more, setMore] = useState(false);
  const [kind, setKind] = useState<'documents' | 'supplements'>('documents');
  const input = useRef<HTMLInputElement>(null);
  const [jobs, setJobs] = useState(sheet.imports || []);
  useEffect(() => setJobs(sheet.imports || []), [sheet.imports]);
  const hasPending = jobs.some((j) => j.state === 'queued' || j.state === 'running');
  useEffect(() => {
    if (!hasPending) return;
    let current = true;
    let timer: ReturnType<typeof setTimeout>;
    async function check() {
      try {
        const list = await importJobs(sheet.id);
        if (!current) return;
        if (list.some((j) => j.state === 'queued' || j.state === 'running')) {
          setJobs(list);
        } else {
          const latest = await readSheet(sheet.id);
          if (current) {
            setJobs(list);
            onChange(latest);
          }
          return;
        }
      } catch (e) {
        if (current) setError(describe(e));
      }
      if (current) timer = setTimeout(check, 1500);
    }
    timer = setTimeout(check, 800);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [sheet.id, hasPending, onChange]);
  const latest = sheet.documents?.[0];
  const canWrite = sheet.role !== 'viewer';
  useEffect(() => {
    if (open !== 'history') return;
    let active = true;
    auditTrail(sheet.id)
      .then((data) => {
        if (active) {
          setEvents(data);
          setMore(data.length === 50);
        }
      })
      .catch((e) => {
        if (active) setError(describe(e));
      });
    return () => {
      active = false;
    };
  }, [sheet, open]);
  async function change(action: () => Promise<unknown>) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      await action();
      onChange(await readSheet(sheet.id));
    } catch (e) {
      setError(describe(e));
    } finally {
      setBusy(false);
    }
  }
  const toggle = (tab: string) => {
    setOpen(open === tab ? '' : tab);
    setError('');
  };
  return (
    <section className="ws-project-controls" aria-label="项目管理">
      <div className="ws-actions">
        <button
          className="ws-button"
          aria-expanded={open === 'documents'}
          onClick={() => toggle('documents')}
        >
          投标成稿{latest ? ' · V' + latest.revision : ''}
        </button>
        <button
          className="ws-button"
          aria-expanded={open === 'supplements'}
          onClick={() => toggle('supplements')}
        >
          招标补遗 · {sheet.supplements?.length || 0}
        </button>
        <button className="ws-button" aria-expanded={open === 'members'} onClick={() => toggle('members')}>
          项目成员 · {sheet.members?.length}
        </button>
        <button className="ws-button" aria-expanded={open === 'history'} onClick={() => toggle('history')}>
          操作记录
        </button>
      </div>
      {jobs
        .filter((j) => j.state === 'queued' || j.state === 'running' || j.state === 'failed')
        .map((j) => (
          <p
            key={j.id}
            role={j.state === 'failed' ? 'alert' : 'status'}
            className={j.state === 'failed' ? 'ws-error' : 'ws-muted'}
          >
            {j.kind === 'documents' ? '投标成稿' : '招标补遗'} ·{' '}
            {j.state === 'failed'
              ? j.message
              : j.state === 'queued'
                ? '已接收文件，正在排队。可离开本页，稍后继续。'
                : '后台解析中，已处理 ' + j.progress + ' / ' + j.total + ' 份文件。可稍后返回。'}
          </p>
        ))}
      {error && (
        <p className="ws-error" role="alert">
          {error}
        </p>
      )}
      {canWrite && (
        <input
          className="sr-only"
          type="file"
          ref={input}
          multiple={kind === 'documents'}
          tabIndex={-1}
          aria-label="选择项目文件"
          accept=".pdf,.docx,.txt,.md"
          onChange={(e) => {
            const files = Array.from(e.target.files || []);
            e.target.value = '';
            if (files.length) void change(() => uploadBid(sheet, files, kind));
          }}
        />
      )}
      {open === 'supplements' && (
        <div className="ws-controls-panel">
          <h2>招标补遗</h2>
          <p className="ws-muted">
            追加采购方发布的澄清或更正文件。已核验条款将转回核验中，复核时可指明替代原条款的补遗位置。
          </p>
          {canWrite && (
            <button
              className="ws-button mt-2"
              disabled={busy}
              onClick={() => {
                setKind('supplements');
                if (input.current) {
                  input.current.multiple = false;
                  input.current.click();
                }
              }}
            >
              {busy ? '正在处理文件…' : '追加补遗文件'}
            </button>
          )}
          {sheet.supplements?.map((s) => (
            <div className="ws-record" key={s.revision}>
              补遗 {s.revision} · {s.filename}
            </div>
          ))}
        </div>
      )}
      {open === 'documents' && (
        <div className="ws-controls-panel">
          <h2>投标成稿</h2>
          <p className="ws-muted">
            {latest
              ? '上传新版时请选齐本版全部分册。引用旧成稿的已核验条款将转为核验中，旧证据仍可查阅。'
              : '选择本版的全部文件，可一次上传多个分册，再逐条关联成稿原文。'}
          </p>
          {canWrite && (
            <button
              className="ws-button mt-2"
              disabled={busy}
              onClick={() => {
                setKind('documents');
                if (input.current) {
                  input.current.multiple = true;
                  input.current.click();
                }
              }}
            >
              {busy ? '正在处理文件…' : latest ? '上传新版成稿' : '上传投标成稿'}
            </button>
          )}
          {sheet.documents?.map((d) => (
            <div key={d.revision} className="ws-record">
              <span>
                V{d.revision} · {d.filename}
                {d.revision === latest?.revision ? '（当前）' : ''}
              </span>
              <button
                className="ws-text"
                onClick={() =>
                  downloadBid(sheet.id, d.revision, d.filename).catch((e) => setError(describe(e)))
                }
              >
                下载此版原件
              </button>
            </div>
          ))}
        </div>
      )}
      {open === 'members' && (
        <div className="ws-controls-panel">
          <h2>项目成员</h2>
          {sheet.members?.map((m) => (
            <div className="ws-record" key={m.name}>
              <span>
                {m.name} · {roles[m.role]}
              </span>
              {sheet.role === 'owner' && m.role !== 'owner' && (
                <button
                  className="ws-text"
                  disabled={busy}
                  onClick={() => change(() => removeMember(sheet.id, m.name))}
                >
                  移除 {m.name}
                </button>
              )}
            </div>
          ))}
          {sheet.role === 'owner' && (
            <form
              className="ws-tools mt-3"
              onSubmit={(e) => {
                e.preventDefault();
                void change(() => manageMember(sheet.id, name.trim(), role));
              }}
            >
              <input
                aria-label="工作区成员姓名"
                className="ws-input"
                placeholder="工作区成员姓名"
                maxLength={100}
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <select aria-label="成员权限" value={role} onChange={(e) => setRole(e.target.value as Role)}>
                <option value="viewer">只读</option>
                <option value="editor">可编辑</option>
              </select>
              <button className="ws-button" disabled={busy || !name.trim()}>
                保存成员权限
              </button>
            </form>
          )}
        </div>
      )}
      {open === 'history' && (
        <div className="ws-controls-panel">
          <h2>操作记录</h2>
          {events.map((e) => (
            <div className="ws-record" key={e.id}>
              <div>
                <b>{e.actor}</b> · {e.action}
                {e.block_id !== null && <span> · {sheet.blocks[e.block_id]?.location}</span>}
                {e.detail && (
                  <details>
                    <summary>记录详情</summary>
                    <p>{eventDetail(e)}</p>
                  </details>
                )}
              </div>
              <time dateTime={e.created}>{new Date(e.created).toLocaleString('zh-CN')}</time>
            </div>
          ))}
          {more && (
            <button
              className="ws-button"
              disabled={busy}
              onClick={async () => {
                setBusy(true);
                try {
                  const data = await auditTrail(sheet.id, events[events.length - 1].id);
                  setEvents([...events, ...data]);
                  setMore(data.length === 50);
                } catch (e) {
                  setError(describe(e));
                } finally {
                  setBusy(false);
                }
              }}
            >
              查看更早记录
            </button>
          )}
        </div>
      )}
    </section>
  );
}

function eventDetail(event: AuditEvent) {
  if (event.block_id === null)
    return event.detail.replace(/ · viewer$/, ' · 只读').replace(/ · editor$/, ' · 可编辑');
  try {
    const r = JSON.parse(event.detail);
    return [
      r.status,
      r.owner && '负责人 ' + r.owner,
      r.note,
      r.exemption,
      r.evidence?.length && r.evidence.length + ' 处佐证',
    ]
      .filter(Boolean)
      .join(' · ');
  } catch {
    return event.detail;
  }
}
