import React from 'react';

interface MarkdownViewProps {
  source: string;
  compact?: boolean;
}

const INLINE_RE = /(\*\*[^*]+\*\*|\*[^*]+\*|🟢|🟡|🔴)/u;
const SEPARATOR_ROW_RE = /^\|?\s*:?-{2,}/;

function inline(text: string): React.ReactNode[] {
  return text.split(INLINE_RE).map((part, idx) => {
    if (!part) return null;
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return <strong key={idx}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith('*') && part.endsWith('*') && part.length > 2) {
      return <em key={idx}>{part.slice(1, -1)}</em>;
    }
    if (part === '🟢') return <i key={idx} className="md-dot is-low" aria-hidden="true" />;
    if (part === '🟡') return <i key={idx} className="md-dot is-medium" aria-hidden="true" />;
    if (part === '🔴') return <i key={idx} className="md-dot is-high" aria-hidden="true" />;
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

function parseTableRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((cell) => cell.trim());
}

export default function MarkdownView({ source, compact = false }: MarkdownViewProps) {
  const lines = source.replace(/\r\n?/g, '\n').split('\n').map((l) => l.trimEnd());
  const blocks: React.ReactNode[] = [];
  let para: string[] = [];
  let list: string[] = [];
  let table: string[] = [];
  let key = 0;

  const flushPara = () => {
    if (!para.length) return;
    blocks.push(
      <p key={key++}>
        {para.map((line, i) => (
          <React.Fragment key={i}>
            {i > 0 && <br />}
            {inline(line)}
          </React.Fragment>
        ))}
      </p>,
    );
    para = [];
  };

  const flushList = () => {
    if (!list.length) return;
    blocks.push(
      <ul key={key++}>
        {list.map((item, i) => (
          <li key={i}>{inline(item)}</li>
        ))}
      </ul>,
    );
    list = [];
  };

  const flushTable = () => {
    if (!table.length) return;
    const dataRows = table.filter((row) => !SEPARATOR_ROW_RE.test(row.trim()));
    if (!dataRows.length) {
      table = [];
      return;
    }
    const [headRow, ...bodyRows] = dataRows;
    const headers = parseTableRow(headRow);
    blocks.push(
      <div className="md-table" key={key++}>
        <table className="report-table">
          <thead>
            <tr>
              {headers.map((cell, i) => (
                <th key={i} className="text-left">
                  {inline(cell)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {bodyRows.map((row, rIdx) => {
              const cells = parseTableRow(row);
              return (
                <tr key={rIdx}>
                  {headers.map((_, cIdx) => (
                    <td key={cIdx}>{inline(cells[cIdx] ?? '')}</td>
                  ))}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>,
    );
    table = [];
  };

  const flushAll = () => {
    flushPara();
    flushList();
    flushTable();
  };

  for (const raw of lines) {
    const trimmed = raw.trim();
    if (!trimmed) {
      flushAll();
      continue;
    }

    if (trimmed === '*（需人工确认）*') {
      flushAll();
      blocks.push(
        <span key={key++} className="badge badge-medium">
          需人工确认
        </span>,
      );
      continue;
    }

    if (/^-{3,}$/.test(trimmed)) {
      flushAll();
      blocks.push(<hr key={key++} />);
      continue;
    }

    if (trimmed.startsWith('### ')) {
      flushAll();
      blocks.push(<h5 key={key++}>{inline(trimmed.slice(4))}</h5>);
      continue;
    }
    if (trimmed.startsWith('## ')) {
      flushAll();
      blocks.push(<h4 key={key++}>{inline(trimmed.slice(3))}</h4>);
      continue;
    }
    if (trimmed.startsWith('# ')) {
      flushAll();
      blocks.push(
        <h3 className="md-h1" key={key++}>
          {inline(trimmed.slice(2))}
        </h3>,
      );
      continue;
    }

    if (trimmed.startsWith('|')) {
      flushPara();
      flushList();
      table.push(trimmed);
      continue;
    }

    if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
      flushPara();
      flushTable();
      list.push(trimmed.slice(2));
      continue;
    }

    flushList();
    flushTable();
    para.push(raw);
  }

  flushAll();

  return <div className={`md-view${compact ? ' md-compact' : ''}`}>{blocks}</div>;
}
