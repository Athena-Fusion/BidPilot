import React, { useState } from 'react';
import type { ReportFile } from '../types';
import { Download, ChevronDown, ChevronUp } from 'lucide-react';

interface ReportViewerProps {
  reports: ReportFile[];
  onExport: (report: ReportFile) => void;
}

export default function ReportViewer({ reports, onExport }: ReportViewerProps) {
  const [index, setIndex] = useState(0);
  const [expanded, setExpanded] = useState(true);
  const report = reports[index];
  if (!report) return <p className="text-sm text-[#697386] py-4">暂无报告</p>;

  return (
    <div className="panel-flush">
      <div className="report-viewer-bar">
        <select
          aria-label="选择报告"
          value={index}
          onChange={(e) => setIndex(Number(e.target.value))}
        >
          {reports.map((r, i) => {
            const heading = r.content.match(/^#\s+(.+)$/m)?.[1].split(' - ')[0];
            return <option key={r.name} value={i}>{heading || r.name}</option>;
          })}
        </select>
        <button
          aria-expanded={expanded}
          aria-controls="report-preview"
          onClick={() => setExpanded(!expanded)}
          className="ws-button"
        >
          {expanded ? <ChevronUp size={15} aria-hidden="true" /> : <ChevronDown size={15} aria-hidden="true" />}
          {expanded ? '收起' : '展开'}
        </button>
        <button onClick={() => onExport(report)} className="ws-button">
          <Download size={14} aria-hidden="true" /> 下载当前报告
        </button>
      </div>
      <div
        id="report-preview"
        role="region"
        aria-label="报告正文"
        tabIndex={0}
        hidden={!expanded}
        className="report-viewer-body"
      >
        <pre>{report.content}</pre>
      </div>
    </div>
  );
}
