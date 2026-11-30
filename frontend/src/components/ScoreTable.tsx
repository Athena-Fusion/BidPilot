import React from 'react';
import type { ScoringItem } from '../types';

interface ScoreTableProps {
  items: ScoringItem[];
  highValueItems?: ScoringItem[];
}

export default function ScoreTable({ items, highValueItems = [] }: ScoreTableProps) {
  if (!items.length) return <div className="text-sm text-slate-600 p-5">暂无评分数据</div>;

  const highNames = new Set(highValueItems.map((h) => h.item));

  return (
    <div className="overflow-x-auto">
      <table role="table" aria-label="评分细则" className="report-table">
        <thead role="rowgroup">
          <tr role="row">
            <th role="columnheader" className="text-left">评分项</th>
            <th role="columnheader" className="text-center">分值或占比</th>
            <th role="columnheader" className="text-center">权重</th>
            <th role="columnheader" className="text-left">得分策略</th>
          </tr>
        </thead>
        <tbody role="rowgroup">
          {items.map((item, i) => {
            const weightCls =
              item.weight === '高'
                ? 'badge badge-high'
                : item.weight === '中'
                  ? 'badge badge-medium'
                  : 'badge badge-neutral';
            const isHigh = highNames.has(item.item);
            return (
              <tr
                role="row"
                key={i}
                className={isHigh ? 'border-l-[3px] border-l-[#1E4B8F] bg-[#F7F9FC]/60' : undefined}
              >
                <td role="cell">
                  <span className="font-medium text-[#0A2540]">{item.item}</span>
                  {item.location && <small className="block text-[#697386] mt-0.5">{item.location}</small>}
                </td>
                <td role="cell" data-label="分值或占比" className="col-nowrap text-center font-semibold text-[#0A2540] tabular-nums">
                  {item.score}{item.unit || '分'}
                </td>
                <td role="cell" data-label="权重" className="col-nowrap text-center">
                  <span className={weightCls}>{item.weight}</span>
                </td>
                <td role="cell" data-label="得分策略">{item.strategy || '-'}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
