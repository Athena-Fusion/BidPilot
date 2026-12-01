import React, { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { session } from '../api/session';
import { api, USE_STATIC_MOCK } from '../api/client';
import type { SampleTender } from '../types';
import AgentFlow from '../components/AgentFlow';
import RiskTable from '../components/RiskTable';
import ScoreTable from '../components/ScoreTable';
import FileUploader from '../components/FileUploader';
import { AlertCircle, AlertTriangle, BarChart3, BookOpen, FileText, FileUp, Loader2, ShieldAlert, Upload, UserCheck } from 'lucide-react';
import { getStoredAnalysisResult, setStoredAnalysisResult } from '../utils/storage';
import { stripIndex } from '../utils/text';

type ResultTab = 'scoring' | 'requirements' | 'risks' | 'trace';

const extractionCapabilities = [
  { icon: FileText, title: '招标摘要与关键事实', desc: '自动识别项目名称、预算、采购人、截止时间与保证金' },
  { icon: BarChart3, title: '评分权重与得分策略', desc: '拆解技术/商务/价格分值占比并标记高权重得分项' },
  { icon: UserCheck, title: '资格条件与风控等级', desc: '梳理资质、业绩、人员与格式要求并评定风险级别' },
  { icon: ShieldAlert, title: '废标风险与依据溯源', desc: '定位报价上限、星号条款及签章风险并关联原文' },
  { icon: BookOpen, title: '标书初稿与响应台账', desc: '联动生成技术方案、条款响应表与合规审查报告' },
];

export default function TenderAnalysis({ maxUploadBytes, modelAvailable }: { maxUploadBytes?: number; modelAvailable?: boolean }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [modelTender, setModelTender] = useState('');
  const [samples, setSamples] = useState<SampleTender[]>([]);
  const [jobs, setJobs] = useState<Awaited<ReturnType<typeof api.analysisJobs>>>([]);
  const [history, setHistory] = useState<Awaited<ReturnType<typeof api.history>>>([]);
  const [result, setResult] = useState(getStoredAnalysisResult);
  const requested = location.state?.tenderId as string | undefined;
  const [selectedId, setSelectedId] = useState(
    requested ?? (location.state?.fresh ? '' : (result?.tender_id ?? '')),
  );
  const [uploadName, setUploadName] = useState(result?.source_file_name ?? '');
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState('');
  const [sampleError, setSampleError] = useState(false);
  const [activityError, setActivityError] = useState('');
  const [activityAttempt, setActivityAttempt] = useState(0);
  const [activeTab, setActiveTab] = useState<ResultTab>('scoring');
  const controller = useRef<AbortController | null>(null);
  const resultHeading = useRef<HTMLHeadingElement>(null);
  const focusResult = useRef(false);
  const busy = loading || uploading;
  const current = selectedId && result?.tender_id === selectedId ? result : null;
  const selectedSample = samples.find((sample) => sample.id === selectedId);
  const selectedName =
    (selectedId.startsWith('upload_') && uploadName) ||
    selectedSample?.name ||
    current?.tender_name;

  useEffect(() => {
    if (loading || !current || !focusResult.current) return;
    focusResult.current = false;
    resultHeading.current?.focus();
  }, [current, loading]);

  const scoring = current?.scoring;
  const scoreBreakdown =
    scoring?.score_breakdown ??
    (scoring &&
      `技术${scoring.technical_score}分 + 商务${scoring.business_score}分 + 价格${scoring.price_score}分`);
  const techScore = scoring?.technical_score ?? 0;
  const bizScore = scoring?.business_score ?? 0;
  const priceScore = scoring?.price_score ?? 0;
  const totalScore = techScore + bizScore + priceScore;
  const hasScoreSplit = totalScore > 0;

  const loadSamples = () => {
    setSampleError(false);
    api
      .listSampleTenders()
      .then(setSamples)
      .catch(() => setSampleError(true));
  };
  useEffect(() => {
    loadSamples();
    return () => {
      controller.current?.abort();
      autoRanKey.current = '';
    };
  }, []);

  useEffect(() => {
    if (!session() || USE_STATIC_MOCK) return;
    let current = true;
    let backgroundWasBusy = false;
    let historyRequest = 0;
    let timer: ReturnType<typeof setTimeout>;
    setActivityError('');
    async function refreshHistory() {
      const request = ++historyRequest;
      try {
        const records = await api.history();
        if (current && request === historyRequest) setHistory(records);
      } catch (e) {
        if (current && request === historyRequest) setActivityError(e instanceof Error ? e.message : '历史分析读取失败。');
      }
    }
    async function refresh() {
      try {
        const list = await api.analysisJobs();
        if (!current) return;
        setJobs(list);
        const pending = list.some((j) => j.state === 'queued' || j.state === 'running');
        if (loading || pending)
          timer = setTimeout(refresh, 1500);
        if (backgroundWasBusy && !pending) void refreshHistory();
        backgroundWasBusy = pending;
      } catch (e) {
        if (current) setActivityError(e instanceof Error ? e.message : '任务进度读取失败。');
      }
    }
    void refreshHistory();
    void refresh();
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [loading, activityAttempt]);

  const runAnalyze = async (targetId: string, force = false) => {
    if (!targetId || (busy && !force)) return;
    const request = new AbortController();
    controller.current = request;
    setLoading(true);
    setError('');
    try {
      const localOnly = targetId.startsWith('upload_') && !(modelAvailable && modelTender === targetId);
      const analysis = await api.analyzeTender(targetId, request.signal, localOnly);
      if (request.signal.aborted) return;
      if (uploadName && targetId.startsWith('upload_')) analysis.source_file_name = uploadName;
      focusResult.current = true;
      setResult(analysis);
      setActiveTab('scoring');
      navigate('/analysis', { replace: true, state: { tenderId: targetId } });
      if (!setStoredAnalysisResult(analysis)) setError('本次结果仅保存在当前标签页内，刷新前请下载报告。');
    } catch (e) {
      if (!request.signal.aborted) setError(e instanceof Error ? e.message : '分析失败，请重试。');
    } finally {
      if (controller.current === request) setLoading(false);
    }
  };

  const handleAnalyze = () => void runAnalyze(selectedId);

  const autoRanKey = useRef('');
  useEffect(() => {
    const state = location.state as { tenderId?: string; autoRun?: boolean; fresh?: boolean } | null;
    if (state?.fresh) {
      setSelectedId('');
      setUploadName('');
      return;
    }
    if (state?.tenderId) {
      setSelectedId(state.tenderId);
      if (!state.tenderId.startsWith('upload_')) setUploadName('');
    }
    if (state?.autoRun && state.tenderId && result?.tender_id !== state.tenderId && !uploading) {
      const key = `${location.key}:${state.tenderId}`;
      if (autoRanKey.current !== key) {
        autoRanKey.current = key;
        void runAnalyze(state.tenderId, true);
      }
    }
  }, [location.key, location.state]);

  const handleFileUpload = async (file: File) => {
    if (busy) return;
    const request = new AbortController();
    controller.current = request;
    setUploading(true);
    setError('');
    try {
      const uploaded = await api.uploadTender(file, request.signal);
      if (request.signal.aborted) return;
      setSelectedId(uploaded.tender_id);
      setUploadName(uploaded.file_name);
    } catch (e) {
      if (!request.signal.aborted) setError(e instanceof Error ? e.message : '上传失败，请重试。');
    } finally {
      if (!request.signal.aborted) setUploading(false);
    }
  };

  const modeLabelText =
    current?.mode === 'llm'
      ? '模型分析'
      : current?.mode === 'mixed'
        ? '模型与规则混合分析'
        : current?.mode === 'static-mock'
          ? '静态演示'
          : '规则分析';

  const highCount = current?.risks.filter((r) => r.severity === 'high').length ?? 0;
  const medCount = current?.risks.filter((r) => r.severity === 'medium').length ?? 0;
  const lowCount = current?.risks.filter((r) => r.severity === 'low').length ?? 0;
  const traces = current?.agent_trace || [];
  const effectiveTab: ResultTab = activeTab === 'trace' && !traces.length ? 'scoring' : activeTab;

  const sampleSelectBlock = (
    <div className="analysis-toolbar-field">
      <label htmlFor="sample" className={current ? 'analysis-toolbar-label' : 'block text-sm font-semibold text-[#0F172A] mb-1.5'}>
        示例项目
      </label>
      <select
        id="sample"
        disabled={busy}
        value={selectedId.startsWith('upload_') ? '' : selectedId}
        onChange={(e) => {
          setSelectedId(e.target.value);
          setUploadName('');
          setError('');
        }}
        className="analysis-select"
      >
        <option value="">请选择示例项目</option>
        {current && !selectedId.startsWith('upload_') && !selectedSample && (
          <option value={selectedId}>{current.tender_name}</option>
        )}
        {samples.map((s) => (
          <option key={s.id} value={s.id}>
            {s.name}（{s.budget}）
          </option>
        ))}
      </select>
      {sampleError && (
        <p role="alert" className="mt-1.5 text-xs text-[#B42318]">
          示例列表加载失败。
          <button onClick={loadSamples} className="underline font-semibold">
            重试
          </button>
        </p>
      )}
    </div>
  );

  const uploadBlock = USE_STATIC_MOCK ? (
    <p className="report-note text-xs">上传自己的文件需要连接后端服务。</p>
  ) : !session() ? (
    <Link className={`analysis-upload analysis-login${current ? ' analysis-upload-compact' : ''}`} to="/workspace" state={{ from: '/analysis' }}>
      <span className="analysis-upload-icon" aria-hidden="true">
        <Upload size={current ? 14 : 17} />
      </span>
      <span>
        <strong>登录后上传招标文件</strong>
        {!current && <small>支持 TXT、MD、DOCX、PDF，最大 {Math.floor((maxUploadBytes ?? 52428800) / 1048576)} MB</small>}
      </span>
    </Link>
  ) : (
    <FileUploader
      compact={!!current}
      maxSizeBytes={maxUploadBytes}
      disabled={busy}
      onFileSelect={handleFileUpload}
      onValidationError={setError}
    />
  );

  const intakeSection = (
    <div className="analysis-controls">
      <section className="panel analysis-intake" aria-labelledby="analysis-intake-heading">
        {!current && (
          <h2 id="analysis-intake-heading">
            <FileUp size={16} aria-hidden="true" />
            <span>招标文件</span>
          </h2>
        )}

        {current ? (
          <div className="analysis-toolbar" aria-labelledby="analysis-intake-heading">
            <span id="analysis-intake-heading" className="sr-only">招标文件</span>
            {sampleSelectBlock}
            <div className="analysis-toolbar-field">
              <span className="analysis-toolbar-label">本地文件</span>
              {uploadBlock}
            </div>
            <button
              onClick={handleAnalyze}
              disabled={!selectedId || busy}
              className="ws-button primary"
            >
              {loading && <Loader2 size={15} className="animate-spin" aria-hidden="true" />}
              {loading ? '分析中…' : '开始分析'}
            </button>
          </div>
        ) : (
          <>
            <div className="analysis-inputs">
              {sampleSelectBlock}
              <div className="analysis-divider" aria-hidden="true">或</div>
              {uploadBlock}
            </div>
            <div className="analysis-run">
              <button
                onClick={handleAnalyze}
                disabled={!selectedId || busy}
                className="ws-button primary"
              >
                {loading && <Loader2 size={15} className="animate-spin" aria-hidden="true" />}
                {loading ? '分析中…' : '开始分析'}
              </button>
            </div>
          </>
        )}

        {modelAvailable && selectedId.startsWith('upload_') && (
          <label className="flex items-start gap-2 text-xs text-[#334155] mt-3">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={modelTender === selectedId}
              disabled={busy}
              onChange={(e) => setModelTender(e.target.checked ? selectedId : '')}
            />
            <span>
              使用工作区配置的模型服务
              <small className="block text-[#64748B]">勾选后，服务将收到本次招标正文或节选。默认在工作区内使用规则分析。</small>
            </span>
          </label>
        )}

        {(uploading || (selectedId.startsWith('upload_') && selectedName)) && (
          <p role="status" className="report-note text-xs mt-2.5">
            {uploading ? '正在上传文件…' : `分析对象：${selectedName}`}
          </p>
        )}
      </section>

      {activityError && (
        <div className="callout is-danger" role="alert">
          <AlertCircle className="callout-icon" size={16} aria-hidden="true" />
          <div className="callout-body">
            历史分析或任务进度未能更新。{activityError}{' '}
            <button className="underline font-semibold" onClick={() => setActivityAttempt((n) => n + 1)}>
              重新读取记录
            </button>
          </div>
        </div>
      )}

      {jobs.some((j) => j.state === 'queued' || j.state === 'running') && (
        <section className="panel" aria-label="后台分析">
          <h2 className="text-sm font-semibold mb-1.5">后台分析</h2>
          {jobs
            .filter((j) => j.state === 'queued' || j.state === 'running')
            .map((j) => (
              <p className="ws-muted" key={j.id}>
                {j.filename || '示例文件'} · {j.state === 'queued' ? '等待处理' : '正在解析和分析'}
                。可以离开页面，完成后从历史分析打开。
              </p>
            ))}
        </section>
      )}

      {jobs[0]?.state === 'failed' && !loading && (
        <div className="callout is-danger" role="alert">
          <AlertCircle className="callout-icon" size={16} aria-hidden="true" />
          <div className="callout-body">最近一次后台分析未完成。{jobs[0].message}</div>
        </div>
      )}

      {history.length > 0 && (
        <details className="panel">
          <summary className="cursor-pointer font-semibold text-sm text-[#0F172A]">
            我的历史分析（最近 {history.length} 份）
          </summary>
          <div className="mt-2">
            {history.map((h) => (
              <div className="ws-record" key={h.id}>
                <button
                  className="ws-text"
                  disabled={busy}
                  onClick={async () => {
                    const request = new AbortController();
                    controller.current = request;
                    setLoading(true);
                    setError('');
                    try {
                      const saved = await api.loadAnalysis(h.id, request.signal);
                      if (request.signal.aborted) return;
                      setStoredAnalysisResult(saved);
                      setSelectedId(saved.tender_id);
                      setUploadName(saved.source_file_name || '');
                      focusResult.current = true;
                      setResult(saved);
                      setActiveTab('scoring');
                      navigate('/analysis', { replace: true, state: { tenderId: saved.tender_id } });
                    } catch (e) {
                      if (!request.signal.aborted) setError(e instanceof Error ? e.message : '读取失败。');
                    } finally {
                      if (!request.signal.aborted) setLoading(false);
                    }
                  }}
                >
                  {h.title}
                </button>
                <time>{new Date(h.created).toLocaleString('zh-CN')}</time>
              </div>
            ))}
          </div>
        </details>
      )}

      {error && (
        <div role="alert" className="callout is-danger">
          <AlertCircle className="callout-icon" size={16} aria-hidden="true" />
          <div className="callout-body">{error}</div>
        </div>
      )}

      {loading && <AgentFlow traces={[]} running />}
    </div>
  );

  return (
    <div className="report-page analysis-page">
      <header className="page-head">
        <div>
          <h1>招标分析</h1>
          <p className="page-sub">选择示例或上传招标文件，自动提取摘要、资格、评分与风险。</p>
        </div>
      </header>

      <div className="analysis-layout" data-has-result={!!current}>
        {!current ? (
          <div className="analysis-intake-grid">
            {intakeSection}
            <aside className="panel" aria-label="解析维度说明">
              <div className="card-head">
                <h2>解析输出维度</h2>
                <span className="badge badge-neutral">TXT / MD / DOCX / PDF</span>
              </div>
              <ul className="analysis-guide-list">
                {extractionCapabilities.map((item) => {
                  const Icon = item.icon;
                  return (
                    <li key={item.title}>
                      <Icon size={15} strokeWidth={1.75} aria-hidden="true" />
                      <div>
                        <strong>{item.title}</strong>
                        <span>{item.desc}</span>
                      </div>
                    </li>
                  );
                })}
              </ul>
              {samples.length > 0 && (
                <div className="analysis-guide-samples">
                  <span>快速选用示例</span>
                  <div className="analysis-quick-picks">
                    {samples.map((s) => (
                      <button
                        key={s.id}
                        type="button"
                        disabled={busy}
                        className="analysis-quick-pick"
                        onClick={() => {
                          setSelectedId(s.id);
                          setUploadName('');
                          setError('');
                          void runAnalyze(s.id);
                        }}
                      >
                        <span>{s.name}</span>
                        <b>{s.budget}</b>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </aside>
          </div>
        ) : (
          intakeSection
        )}

        {current && !loading && (
          <article className="analysis-results">
            {/* 基本信息：非对称 12 列摘要矩阵 */}
            <section className="panel-flush analysis-summary">
              <div className="panel-head">
                <div className="card-head-meta">
                  <h2 ref={resultHeading} tabIndex={-1}>招标摘要</h2>
                  <span className="badge badge-brand">{modeLabelText}</span>
                </div>
                <Link className="ws-button primary" to="/responses">
                  进入条款响应表
                </Link>
              </div>
              {current.source_note && (
                <div className="callout is-warning m-4 mb-0">
                  <AlertTriangle className="callout-icon" size={16} aria-hidden="true" />
                  <div className="callout-body">{current.source_note}</div>
                </div>
              )}
              <dl className="analysis-facts">
                <div><dt>项目名称</dt><dd>{current.basic_info.project_name}</dd></div>
                <div><dt>预算</dt><dd>{current.basic_info.budget}</dd></div>
                <div><dt>截止时间</dt><dd>{current.basic_info.deadline}</dd></div>
                <div><dt>采购人</dt><dd>{current.basic_info.buyer}</dd></div>
                <div><dt>服务周期</dt><dd>{current.basic_info.service_period || '待核对'}</dd></div>
                <div><dt>保证金</dt><dd>{current.basic_info.bid_bond || '待核对'}</dd></div>
              </dl>
            </section>

            {/* 分组明细面板：告别 5 屏长墙 */}
            <section className="panel-flush" aria-label="招标解析明细">
              <div role="tablist" aria-label="解析明细分类" className="sub-tabs">
                <button
                  type="button"
                  role="tab"
                  aria-selected={effectiveTab === 'scoring'}
                  className="sub-tab"
                  onClick={() => setActiveTab('scoring')}
                >
                  <span>评分规则</span>
                  <span className="sub-tab-count">{current.scoring.items.length}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={effectiveTab === 'requirements'}
                  className="sub-tab"
                  onClick={() => setActiveTab('requirements')}
                >
                  <span>资格要求</span>
                  <span className="sub-tab-count">{current.requirements.length}</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={effectiveTab === 'risks'}
                  className="sub-tab"
                  onClick={() => setActiveTab('risks')}
                >
                  <span>风险概览</span>
                  <span className="sub-tab-count">{current.risks.length}</span>
                  {highCount > 0 && <span className="badge badge-high">高 {highCount}</span>}
                </button>
                {traces.length > 0 && (
                  <button
                    type="button"
                    role="tab"
                    aria-selected={effectiveTab === 'trace'}
                    className="sub-tab"
                    onClick={() => setActiveTab('trace')}
                  >
                    <span>分析记录</span>
                    <span className="sub-tab-count">{traces.length}</span>
                  </button>
                )}
              </div>

              {effectiveTab === 'scoring' && (
                <div>
                  <div className="panel-head">
                    <h2>评分细则与权重</h2>
                    <span className="badge badge-brand">{scoreBreakdown || '分项分值待核对'}</span>
                  </div>
                  {hasScoreSplit && (
                    <div className="score-split">
                      <div className="score-split-bar" aria-hidden="true">
                        {techScore > 0 && <div className="score-split-tech" style={{ width: `${(techScore / totalScore) * 100}%` }} />}
                        {bizScore > 0 && <div className="score-split-biz" style={{ width: `${(bizScore / totalScore) * 100}%` }} />}
                        {priceScore > 0 && <div className="score-split-price" style={{ width: `${(priceScore / totalScore) * 100}%` }} />}
                      </div>
                      <div className="score-split-legend">
                        <span><i style={{ background: '#1E4B8F' }} />技术 {techScore}分</span>
                        <span><i style={{ background: '#475569' }} />商务 {bizScore}分</span>
                        <span><i style={{ background: '#0D9488' }} />价格 {priceScore}分</span>
                      </div>
                    </div>
                  )}
                  {current.scoring.warnings?.map((warning) => (
                    <div key={warning} className="callout is-warning m-4 mb-0">
                      <AlertTriangle className="callout-icon" size={16} aria-hidden="true" />
                      <div className="callout-body">{warning}</div>
                    </div>
                  ))}
                  <ScoreTable items={current.scoring.items} highValueItems={current.scoring.high_value_items} />
                </div>
              )}

              {effectiveTab === 'requirements' && (
                <div>
                  <div className="panel-head">
                    <h2>资格要求</h2>
                    <span className="badge badge-neutral">{current.requirements.length} 项</span>
                  </div>
                  {!current.requirements.length && <p className="report-note p-5">未识别到资格条款，请核对原文。</p>}
                  <ul className="analysis-requirements">
                    {current.requirements.map((r, i) => (
                      <li key={i}>
                        <span
                          className={`badge ${
                            r.risk_level === 'high'
                              ? 'badge-high'
                              : r.risk_level === 'medium'
                                ? 'badge-medium'
                                : 'badge-low'
                          }`}
                        >
                          {r.risk_level === 'high' ? '高' : r.risk_level === 'medium' ? '中' : '低'}
                        </span>
                        <span className="badge badge-neutral">{r.type}</span>
                        <span>{stripIndex(r.requirement)}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {effectiveTab === 'risks' && (
                <div>
                  <div className="panel-head">
                    <h2>风险概览（{current.risks.length}项）</h2>
                    <div className="card-head-meta">
                      <span className="badge badge-high">高 {highCount}</span>
                      <span className="badge badge-medium">中 {medCount}</span>
                      <span className="badge badge-low">低 {lowCount}</span>
                    </div>
                  </div>
                  <RiskTable risks={current.risks} />
                </div>
              )}

              {effectiveTab === 'trace' && traces.length > 0 && (
                <div>
                  <div className="panel-head">
                    <h2>Agent 执行记录</h2>
                    <span className="badge badge-neutral">{traces.length} 步</span>
                  </div>
                  <AgentFlow traces={traces} embedded />
                </div>
              )}
            </section>
          </article>
        )}
      </div>
    </div>
  );
}
