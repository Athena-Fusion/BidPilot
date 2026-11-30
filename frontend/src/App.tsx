import React, { useState, useEffect } from 'react';
import { HashRouter, Routes, Route, Link } from 'react-router-dom';
import { Compass } from 'lucide-react';
import Workspace from './pages/Workspace';
import Layout from './components/Layout';
import ResponseWorksheet from './pages/ResponseWorksheet';
import Dashboard from './pages/Dashboard';
import TenderAnalysis from './pages/TenderAnalysis';
import RiskReview from './pages/RiskReview';
import BidStrategy from './pages/BidStrategy';
import DocumentWriter from './pages/DocumentWriter';
import ComplianceReview from './pages/ComplianceReview';
import { api, USE_STATIC_MOCK } from './api/client';
import type { HealthResult } from './types';

function AppContent() {
  const [health, setHealth] = useState<HealthResult | 'offline' | null>(null);

  const refreshHealth = () => {
    setHealth(null);
    api.health().then(setHealth).catch(() => setHealth('offline'));
  };
  useEffect(refreshHealth, []);

  return (
    <Layout modeLabel={health === 'offline' ? '分析服务未连接' : !health ? '正在连接分析服务' : USE_STATIC_MOCK ? '静态演示' : health.mock_mode ? '本地规则分析' : health.model_configured ? '模型服务已配置' : '模型未配置 · 使用规则核验'}>
      <Routes>
        <Route path="/" element={<Dashboard health={health} refreshHealth={refreshHealth} />} />
        <Route path="/workspace" element={<Workspace />} />
        <Route path="/analysis" element={<TenderAnalysis maxUploadBytes={health && health!=='offline' ? health.max_upload_bytes : undefined} modelAvailable={!!health && health!=='offline' && !health.mock_mode && health.model_configured}/>} />
        <Route path="/responses" element={<ResponseWorksheet />} />
        <Route path="/responses/:id" element={<ResponseWorksheet />} />
        <Route path="/risk" element={<RiskReview />} />
        <Route path="/strategy" element={<BidStrategy />} />
        <Route path="/document" element={<DocumentWriter />} />
        <Route path="/compliance" element={<ComplianceReview />} />
        <Route path="*" element={<section className="report-empty">
          <div className="mb-3 grid h-11 w-11 place-items-center rounded-lg border border-[#C7DAF5] bg-[#EDF3FC] text-[#1E4B8F]" aria-hidden="true">
            <Compass size={20} strokeWidth={1.75} />
          </div>
          <h1>页面未找到</h1>
          <p className="mt-2">请检查打开的链接，或返回工作台选择项目。</p>
          <Link className="ws-button primary mt-4" to="/">返回工作台</Link>
        </section>} />
      </Routes>
    </Layout>
  );
}

export default function App() {
  return (
    <HashRouter>
      <AppContent />
    </HashRouter>
  );
}
