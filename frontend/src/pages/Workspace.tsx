import { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { ChevronRight, Eye, EyeOff, KeyRound, Loader2 } from 'lucide-react';
import { API_BASE, USE_STATIC_MOCK } from '../api/client';
import { mockSampleTenders } from '../api/mockData';
import { endSession, InvalidMemberKey, login, session } from '../api/session';
import './workspace.css';

const sample = mockSampleTenders.find(project => project.id === 'sample_001')!;

export default function Workspace() {
  const [key, setKey] = useState('');
  const [visible, setVisible] = useState(false);
  const [error, setError] = useState<{ message: string; field: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => () => pending.current?.abort(), []);
  const location = useLocation();
  const navigate = useNavigate();
  const member = session();

  function returnToProject() {
    const path = location.state?.from;
    navigate(typeof path === 'string' && /^\/(?![\/\\])/.test(path) ? path : '/responses', { replace: true });
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!key.trim()) {
      setError({ message: '请先输入成员访问密钥。', field: true });
      input.current?.focus();
      return;
    }
    setBusy(true);
    setVisible(false);
    setError(null);
    const request = new AbortController();
    pending.current = request;
    try {
      await login(API_BASE, key.trim(), request.signal);
      if (!request.signal.aborted) returnToProject();
    } catch (e) {
      if (!request.signal.aborted) {
        const field = e instanceof InvalidMemberKey;
        setError({ message: e instanceof Error ? e.message : '登录失败，请重试。', field });
        if (field) input.current?.focus();
      }
    } finally {
      if (!request.signal.aborted) setBusy(false);
    }
  }

  return (
    <div className="access-page">
      <div className="access-card">
        <div className="access-content">
          <header className="access-header">
            <div className="access-badge" aria-hidden="true">
              <KeyRound size={20} strokeWidth={1.75} />
            </div>
            <div>
              <h1>我的工作区</h1>
              <p>{member ? `当前成员：${member.name}` : '登录后可查看获邀项目和团队核验记录。'}</p>
            </div>
          </header>
          {USE_STATIC_MOCK ? (
            <p className="access-note">当前为静态演示。连接分析服务后可登录工作区。</p>
          ) : member ? (
            <section className="access-form access-member-actions">
              <Link className="ws-button primary" to="/responses">查看项目</Link>
              <button className="access-signout" onClick={() => { endSession(); returnToProject(); }}>退出登录</button>
            </section>
          ) : (
            <form className="access-form" onSubmit={submit} noValidate>
              <label htmlFor="workspace-key">成员访问密钥</label>
              <div className="access-input" data-invalid={!!error?.field}>
                <input id="workspace-key" ref={input} type={visible ? 'text' : 'password'}
                  placeholder="请输入管理员发放的访问密钥"
                  autoComplete="current-password" autoCapitalize="none" spellCheck={false}
                  required readOnly={busy} aria-invalid={!!error?.field}
                  aria-describedby={error ? 'workspace-key-error workspace-key-hint' : 'workspace-key-hint'}
                  value={key} onChange={e => { setKey(e.target.value); setError(null); }} />
                <button type="button" className="access-reveal" disabled={busy}
                  aria-label={visible ? '隐藏密钥' : '显示密钥'} title={visible ? '隐藏密钥' : '显示密钥'}
                  onClick={() => setVisible(!visible)}>
                  {visible ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
              <p id="workspace-key-hint">使用工作区管理员发给你的个人密钥。</p>
              {error && <p id="workspace-key-error" className="access-error" role="alert">{error.message}</p>}
              <button type="submit" className="access-submit" disabled={busy} aria-busy={busy}>
                {busy ? <>正在登录… <Loader2 size={16} className="animate-spin" aria-hidden="true" /></> : '进入工作区'}
              </button>
            </form>
          )}
        </div>
        <div className="access-preview">
          <Link to={'/responses/demo-' + sample.id} className="access-preview-link">
            <div>
              <strong>浏览智慧园区示例</strong>
              <span>可直接查看示例的条款原文和响应表。</span>
            </div>
            <ChevronRight size={16} aria-hidden="true" />
          </Link>
        </div>
      </div>
    </div>
  );
}
