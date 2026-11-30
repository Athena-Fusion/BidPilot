import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertTriangle,
  ArrowRight,
  FolderOpen,
  PenLine,
  Plus,
  ScanSearch,
  ShieldAlert,
  Table2,
} from 'lucide-react';
import { api, USE_STATIC_MOCK } from '../api/client';
import { session } from '../api/session';
import type { SampleTender, HealthResult } from '../types';
import { getStoredAnalysisResult } from '../utils/storage';
import './dashboard.css';

interface DashboardProps {
  health: HealthResult | 'offline' | null;
  refreshHealth: () => void;
}

const capabilityModules = [
  { to: '/analysis', icon: ScanSearch, title: '招标分析', desc: '提取项目摘要、评分权重与资格要求' },
  { to: '/responses', icon: Table2, title: '条款响应表', desc: '按招标原文逐条分派、核验与导出' },
  { to: '/risk', icon: ShieldAlert, title: '风险与合规', desc: '识别报价超限、签章及星号废标风险' },
  { to: '/document', icon: PenLine, title: '标书与导出', desc: '生成方案初稿、响应表及可编辑 Word' },
];

export default function Dashboard({ health, refreshHealth }: DashboardProps) {
  const [samples, setSamples] = useState<SampleTender[] | null>(null);
  const [sampleError, setSampleError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const last = getStoredAnalysisResult();
  const member = session();
  useEffect(() => {
    let active = true;
    setSampleError(false);
    api.listSampleTenders().then(list => { if (active) setSamples(list); })
      .catch(() => { if (active) setSampleError(true); });
    return () => { active = false; };
  }, [attempt]);

  const highRiskCount = last ? last.risks.filter(r => r.severity === 'high').length : 0;
  const passRateText = last?.compliance.pass_rate || '待人工核验';
  const passRateIsNumeric = /\d/.test(passRateText);

  return (
    <div className="home-page">
      <header className="page-head">
        <div>
          <h1>投标工作台</h1>
          <p className="page-sub">
            {USE_STATIC_MOCK ? '从示例文件提取资格要求和评分项。' : '上传自己的招标文件，或从一个示例开始。'}
          </p>
        </div>
        <div className="ws-actions">
          <Link className="ws-button primary" to="/analysis" state={{ fresh: true }}>
            <Plus size={15} aria-hidden="true" />新建分析
          </Link>
          {!USE_STATIC_MOCK && (
            <Link
              className="ws-button"
              to={member ? '/responses' : '/workspace'}
              state={member ? undefined : { from: '/responses' }}
            >
              {member ? '已保存的项目' : '登录查看已保存的项目'}
            </Link>
          )}
        </div>
      </header>

      {health === 'offline' && !USE_STATIC_MOCK && (
        <div className="callout is-danger home-service" role="status">
          <AlertTriangle className="callout-icon" size={16} aria-hidden="true" />
          <div className="callout-body">
            分析服务连接失败。<button type="button" onClick={refreshHealth}>重试</button>
          </div>
        </div>
      )}

      {last && (
        <section className="panel-flush home-recent" aria-labelledby="home-recent-heading">
          <div className="panel-head">
            <div className="home-recent-title">
              <h2 id="home-recent-heading">最近分析</h2>
              <Link to="/analysis" state={{ tenderId: last.tender_id }} className="home-project-link">
                <FolderOpen size={14} aria-hidden="true" />
                <span>{last.tender_name}</span>
              </Link>
            </div>
            <div className="card-head-meta">
              <Link to="/responses" className="text-xs font-medium text-[#64748B] hover:text-[#1E4B8F] mr-2">
                条款响应表
              </Link>
              <Link to="/analysis" state={{ tenderId: last.tender_id }} className="home-continue-link">
                <span>继续查看</span>
                <ArrowRight size={14} aria-hidden="true" />
              </Link>
            </div>
          </div>
          <div className="metric-strip">
            <Link to="/risk" className="metric-cell is-danger">
              <span className="metric-label"><i className="metric-dot" aria-hidden="true" />高风险待核验</span>
              <span className="metric-value">{highRiskCount} 项</span>
            </Link>
            <Link to="/risk" className="metric-cell is-warning">
              <span className="metric-label"><i className="metric-dot" aria-hidden="true" />风险总数</span>
              <span className="metric-value">{last.risks.length} 项</span>
            </Link>
            <Link to="/document" className="metric-cell is-brand">
              <span className="metric-label"><i className="metric-dot" aria-hidden="true" />技术方案</span>
              <span className="metric-value">{last.solution.sections.length} 章</span>
            </Link>
            <Link to="/compliance" className="metric-cell is-success">
              <span className="metric-label"><i className="metric-dot" aria-hidden="true" />合规审查</span>
              <span className={`metric-value${passRateIsNumeric ? '' : ' metric-value-text'}`}>
                {passRateText}
              </span>
            </Link>
          </div>
        </section>
      )}

      <section className="home-examples" aria-labelledby="home-samples-heading">
        <div className="home-examples-head">
          <h2 id="home-samples-heading">示例招标项目</h2>
          <span className="badge badge-neutral">{samples ? `${samples.length} 个项目` : '加载中'}</span>
        </div>

        {sampleError ? (
          <div className="panel home-empty" role="alert">
            示例列表读取失败。<button className="text-primary-700" onClick={() => setAttempt(n => n + 1)}>重新读取</button>
          </div>
        ) : samples === null ? (
          <div className="panel home-empty" role="status">正在读取示例项目…</div>
        ) : !samples.length ? (
          <div className="panel home-empty">当前没有可用的示例项目。</div>
        ) : (
          <div className="panel-flush">
            <div className="home-ledger-head" aria-hidden="true">
              <span>项目名称与采购范围</span>
              <span>行业领域</span>
              <span className="text-right">采购预算</span>
              <span className="text-right">操作</span>
            </div>
            <ul className="home-samples">
              {samples.map(sample => (
                <li key={sample.id}>
                  <Link to="/analysis" state={{ tenderId: sample.id }} className="home-sample-row">
                    <div className="home-sample-main">
                      <strong>{sample.name}</strong>
                      <p>{sample.description || sample.industry}</p>
                    </div>
                    <div className="home-sample-industry">
                      {sample.industry ? <span className="badge badge-neutral">{sample.industry}</span> : <span className="text-slate-400">—</span>}
                    </div>
                    <div className="home-sample-budget">
                      <small>采购预算</small>
                      <b>{sample.budget}</b>
                    </div>
                    <span className="home-sample-action">
                      分析 <ArrowRight size={14} aria-hidden="true" />
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>

      <section className="panel-flush" aria-label="核心功能入口">
        <div className="home-modules-strip">
          {capabilityModules.map((mod) => {
            const Icon = mod.icon;
            return (
              <Link key={mod.title} to={mod.to} className="home-module-cell">
                <div className="home-module-head">
                  <Icon size={15} strokeWidth={1.75} aria-hidden="true" />
                  <strong>{mod.title}</strong>
                </div>
                <p>{mod.desc}</p>
              </Link>
            );
          })}
        </div>
      </section>
    </div>
  );
}
