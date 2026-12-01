import React from 'react';
import type { ResponseTableRow } from '../types';
import { stripIndex } from '../utils/text';

interface ResponseTableProps {
  rows: ResponseTableRow[];
  title?: string;
  clauses?: string[];
}

const deviationConfig: Record<string, string> = {
  '正偏离': 'badge badge-brand',
  '无偏离': 'badge badge-low',
  '需人工确认': 'badge badge-medium',
};

export default function ResponseTable({ rows, title, clauses }: ResponseTableProps) {
  if (!rows.length) return <div className="text-sm text-[#697386] p-5">暂无响应表数据</div>;

  const showClauses = !!clauses && clauses.length === rows.length;

  return (
    <div>
      {title && <h4 className="text-sm font-medium text-[#0A2540] mb-2">{title}</h4>}
      <div className="overflow-x-auto">
        <table role="table" aria-label="条款响应明细" className="report-table">
          <thead role="rowgroup">
            <tr role="row">
              {showClauses && <th role="columnheader" className="text-left">条款</th>}
              <th role="columnheader" className="text-center w-14">序号</th>
              <th role="columnheader" className="text-left">招标要求</th>
              <th role="columnheader" className="text-left" style={{ minWidth: '9rem' }}>响应内容</th>
              <th role="columnheader" className="text-center">偏离</th>
            </tr>
          </thead>
          <tbody role="rowgroup">
            {rows.map((r, i) => (
              <tr role="row" key={r.id}>
                {showClauses && (
                  <td role="cell" className="col-nowrap font-semibold text-[#0F172A]">{clauses[i]}</td>
                )}
                <td role="cell" data-label="序号" className="col-nowrap text-center text-[#697386] font-medium tabular-nums">{r.id}</td>
                <td role="cell" data-label="招标要求" className="whitespace-pre-line font-medium text-[#0A2540]">
                  {stripIndex(r.tender_requirement)}
                  {r.source_location && <div className="mt-1 text-xs font-normal text-[#697386]">原文：{r.source_location}</div>}
                </td>
                <td role="cell" data-label="响应内容">{r.response}</td>
                <td role="cell" data-label="偏离" className="col-nowrap text-center">
                  <span className={deviationConfig[r.deviation] || (r.deviation ? 'badge badge-medium' : 'badge badge-neutral')}>
                    {r.deviation || '-'}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
