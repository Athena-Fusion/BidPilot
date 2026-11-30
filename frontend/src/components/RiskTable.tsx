import React from 'react';
import type { RiskItem } from '../types';

interface RiskTableProps {
  risks: RiskItem[];
}

const severityConfig: Record<string, { label: string; cls: string }> = {
  high: { label: '高', cls: 'badge badge-high' },
  medium: { label: '中', cls: 'badge badge-medium' },
  low: { label: '低', cls: 'badge badge-low' },
};

export default function RiskTable({ risks }: RiskTableProps) {
  if (!risks.length) return <div className="text-sm text-slate-600 p-5">暂无风险数据</div>;

  return (
    <div className="overflow-x-auto">
      <table role="table" aria-label="风险清单" className="report-table">
        <thead role="rowgroup">
          <tr role="row">
            <th role="columnheader" className="text-left">风险项</th>
            <th role="columnheader" className="text-left">类型</th>
            <th role="columnheader" className="text-center">等级</th>
            <th role="columnheader" className="text-left">处理建议</th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          {risks.map((r, i) => {
            const cfg = severityConfig[r.severity] || severityConfig.medium;
            return (
              <tr role="row" key={i}>
                <td role="cell">
                  <span className="font-medium text-[#0A2540]">{r.risk}</span>
                  {r.evidence && (
                    <details className="mt-1.5 text-xs">
                      <summary className="cursor-pointer py-0.5">查看依据</summary>
                      <p className="mt-1 whitespace-pre-wrap break-words leading-relaxed text-[#697386]">{r.evidence}</p>
                    </details>
                  )}
                </td>
                <td role="cell" data-label="类型" className="col-nowrap text-[#697386]">{r.risk_type}</td>
                <td role="cell" data-label="等级" className="col-nowrap text-center">
                  <span className={cfg.cls}>{cfg.label}</span>
                </td>
                <td role="cell" data-label="处理建议">{r.action}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
