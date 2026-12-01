import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { Link, NavLink, useLocation, useNavigationType } from 'react-router-dom';
import {
  ChevronRight,
  Compass,
  LayoutGrid,
  Menu,
  PenLine,
  Scale,
  ScanSearch,
  ShieldAlert,
  Table2,
  UserRound,
  X,
} from 'lucide-react';
import { session } from '../api/session';
import { USE_STATIC_MOCK } from '../api/client';
import { reportPages } from '../reportNavigation';
import { getStoredAnalysisResult } from '../utils/storage';

const navItems = [
  { path: '/', label: '工作台', icon: LayoutGrid },
  { path: '/analysis', label: '招标分析', icon: ScanSearch },
  { path: '/responses', label: '条款响应表', icon: Table2 },
];

const reportIcons: Record<string, typeof ShieldAlert> = {
  '/risk': ShieldAlert,
  '/strategy': Compass,
  '/document': PenLine,
  '/compliance': Scale,
};

export default function Layout({ children, modeLabel }: { children: ReactNode; modeLabel: string }) {
  const { pathname } = useLocation();
  const navigation = useNavigationType();
  const [open, setOpen] = useState(false);
  const [activeAnalysis, setActiveAnalysis] = useState(getStoredAnalysisResult);
  const main = useRef<HTMLElement>(null);
  const menu = useRef<HTMLButtonElement>(null);
  const topbar = useRef<HTMLElement>(null);
  const sidebar = useRef<HTMLElement>(null);
  const previous = useRef(pathname);
  const report = reportPages.find((item) => item.path === pathname);
  const current =
    report?.label ||
    navItems.find((item) => pathname === item.path || pathname.startsWith(item.path + '/'))?.label ||
    (pathname === '/workspace' ? '我的工作区' : '页面未找到');

  useLayoutEffect(() => {
    document.title = current + ' · BidPilot';
    setActiveAnalysis(getStoredAnalysisResult());
    if (previous.current === pathname) return;
    previous.current = pathname;
    setOpen(false);
    if (navigation !== 'POP') window.scrollTo(0, 0);
    main.current?.focus({ preventScroll: true });
  }, [pathname, navigation, current]);

  useEffect(() => {
    const sync = () => setActiveAnalysis(getStoredAnalysisResult());
    window.addEventListener('bidpilot:analysis-changed', sync);
    return () => window.removeEventListener('bidpilot:analysis-changed', sync);
  }, []);

  useEffect(() => {
    if (!open) return;
    function outside(e: PointerEvent) {
      const target = e.target as Node;
      if (!topbar.current?.contains(target) && !sidebar.current?.contains(target)) {
        setOpen(false);
      }
    }
    function escape(e: KeyboardEvent) {
      if (e.key === 'Escape') {
        setOpen(false);
        menu.current?.focus();
      }
    }
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);

  const member = session();
  const accountState = { from: pathname === '/workspace' ? '/responses' : pathname };
  const statusTone = modeLabel.includes('未连接')
    ? 'offline'
    : modeLabel.includes('正在连接')
      ? 'connecting'
      : 'online';
  const highRiskCount = activeAnalysis ? activeAnalysis.risks.filter((r) => r.severity === 'high').length : 0;

  return (
    <div className="app-shell">
      <a
        href="#main-content"
        className="shell-skip"
        onClick={(event) => {
          event.preventDefault();
          setOpen(false);
          main.current?.focus();
        }}
      >
        跳至主要内容
      </a>

      <header ref={topbar} className="shell-topbar">
        <button
          className="shell-menu"
          ref={menu}
          type="button"
          aria-expanded={open}
          aria-controls="work-navigation"
          aria-label={open ? '关闭导航' : '打开导航'}
          onClick={() => setOpen(!open)}
        >
          {open ? <X size={20} aria-hidden="true" /> : <Menu size={20} aria-hidden="true" />}
        </button>
        <Link to="/" className="shell-topbar-brand" onClick={() => setOpen(false)}>
          <img className="shell-mark" src={import.meta.env.BASE_URL + 'favicon.svg'} alt="" />
          <strong>BidPilot</strong>
        </Link>
        {!USE_STATIC_MOCK && (
          <NavLink
            to="/workspace"
            state={accountState}
            onClick={() => setOpen(false)}
            className="shell-topbar-account"
          >
            <UserRound size={15} aria-hidden="true" />
            <span>{member?.name || '登录工作区'}</span>
          </NavLink>
        )}
      </header>

      <div className="shell-scrim" data-open={open} aria-hidden="true" onClick={() => setOpen(false)} />

      <aside ref={sidebar} className="shell-sidebar" data-open={open}>
        <Link to="/" className="shell-sidebar-brand" onClick={() => setOpen(false)}>
          <img className="shell-mark" src={import.meta.env.BASE_URL + 'favicon.svg'} alt="" />
          <span>
            <strong>BidPilot</strong>
            <small>政企投标工作台</small>
          </span>
        </Link>

        <nav id="work-navigation" aria-label="工作台导航">
          <div className="shell-nav-group">
            <span className="shell-nav-title">工作</span>
            {navItems.map(({ path, label, icon: Icon }) => (
              <NavLink
                key={path}
                to={path}
                end={path === '/'}
                onClick={() => setOpen(false)}
                className="shell-nav-link"
              >
                <Icon size={15} strokeWidth={1.75} aria-hidden="true" />
                <span>{label}</span>
              </NavLink>
            ))}
          </div>

          {activeAnalysis && (
            <Link
              to="/analysis"
              state={{ tenderId: activeAnalysis.tender_id }}
              onClick={() => setOpen(false)}
              className="shell-context is-active"
              title={activeAnalysis.tender_name}
            >
              <span className="shell-context-eyebrow">
                <span>当前项目</span>
                {highRiskCount > 0 && <span className="text-[#B42318]">{highRiskCount} 高风险</span>}
              </span>
              <strong className="shell-context-title">{activeAnalysis.tender_name}</strong>
              <span className="shell-context-meta">
                {activeAnalysis.basic_info?.budget || `${activeAnalysis.risks.length} 项风险`}
              </span>
            </Link>
          )}

          <div className={`shell-nav-group${!activeAnalysis ? ' shell-nav-group-divided' : ''}`}>
            <div className="shell-nav-title-row">
              <span className="shell-nav-title">分析报告</span>
              {!activeAnalysis && <span className="shell-nav-hint">未加载</span>}
            </div>
            {reportPages.map(({ path, label }) => {
              const Icon = reportIcons[path] || PenLine;
              return (
                <NavLink
                  key={path}
                  to={path}
                  onClick={() => setOpen(false)}
                  data-empty={!activeAnalysis || undefined}
                  className="shell-nav-link"
                >
                  <Icon size={15} strokeWidth={1.75} aria-hidden="true" />
                  <span>{label}</span>
                </NavLink>
              );
            })}
          </div>
        </nav>

        <div className="shell-sidebar-foot">
          <div className="shell-status-pill" role="status">
            <span className="shell-icon-slot" aria-hidden="true">
              <span className="shell-status-dot" data-tone={statusTone} />
            </span>
            <span>{modeLabel}</span>
          </div>
          {!USE_STATIC_MOCK && (
            <NavLink
              to="/workspace"
              state={accountState}
              onClick={() => setOpen(false)}
              className="shell-account"
            >
              <span className="shell-icon-slot" aria-hidden="true">
                <UserRound size={15} strokeWidth={1.75} />
              </span>
              <span className="shell-account-label">{member?.name || '登录工作区'}</span>
              <ChevronRight size={14} className="shell-account-chevron" aria-hidden="true" />
            </NavLink>
          )}
        </div>
      </aside>

      <main id="main-content" ref={main} tabIndex={-1} className="shell-main">
        {children}
      </main>
    </div>
  );
}
