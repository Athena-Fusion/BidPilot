import { Link } from 'react-router-dom';
import { useState } from 'react';
import type { ReportFile } from '../types';
import ReportViewer from '../components/ReportViewer';
import ResponseTableComp from '../components/ResponseTable';
import { AlertCircle, Download, Info } from 'lucide-react';
import { getStoredAnalysisResult } from '../utils/storage';
import EmptyState from '../components/EmptyState';
import ReportHeading from '../components/ReportHeading';
import { api, USE_STATIC_MOCK } from '../api/client';
import { downloadBlob } from '../api/worksheets';

type WriterTab = 'draft' | 'tables' | 'preview';

function jumpToChapter(index: number) {
  const heading = document.getElementById(`draft-chapter-${index}`);
  heading?.scrollIntoView({ block: 'start' });
  heading?.focus({ preventScroll: true });
}

export default function DocumentWriter() {
  const result = getStoredAnalysisResult();
  const [wordError, setWordError] = useState('');
  const [wordBusy, setWordBusy] = useState(false);
  const [tab, setTab] = useState<WriterTab>('draft');

  const download = (report: ReportFile) => {
    downloadBlob(new Blob([report.content], { type: 'text/markdown;charset=utf-8' }), report.name);
  };

  const downloadWord = async () => {
    if (!result || USE_STATIC_MOCK) return;
    setWordBusy(true);
    setWordError('');
    try {
      downloadBlob(
        await api.exportDocx(result.task_id),
        `${result.tender_name || result.task_id}-投标工作稿.docx`,
      );
    } catch (error) {
      setWordError(error instanceof Error ? error.message : 'Word 导出失败，请重试。');
    } finally {
      setWordBusy(false);
    }
  };

  if (!result) {
    return (
      <div className="report-page">
        <ReportHeading title="标书生成" />
        <EmptyState
          variant="document"
          title="暂无标书初稿"
          description="完成招标分析后，将在这里展示技术方案、商务响应与偏离表。"
          highlights={[
            { title: '技术方案初稿', desc: '按评分细则生成方案章节' },
            { title: '商务技术响应表', desc: '逐条对照要求与偏离项' },
            { title: '可编辑 Word 导出', desc: '保留表格与人工核验标记' },
          ]}
        />
      </div>
    );
  }

  const totalTableRows =
    result.business_response.items.length +
    result.response_tables.technical_response.length +
    result.response_tables.business_response.length;

  return (
    <div className="report-page">
      <ReportHeading title="标书生成" project={result}>
        <div className="ws-actions">
          <button
            onClick={downloadWord}
            disabled={wordBusy || USE_STATIC_MOCK}
            className="ws-button primary"
            title={USE_STATIC_MOCK ? '连接后端后可生成 Word' : undefined}
          >
            <Download size={15} aria-hidden="true" /> {wordBusy ? '生成 Word…' : '下载可编辑 Word'}
          </button>
          <button
            onClick={() =>
              download({
                name: `${result.tender_name || result.task_id}-投标报告.md`,
                content: result.reports.files.map((file) => file.content).join('\n\n---\n\n'),
              })
            }
            disabled={!result.reports.files.length}
            className="ws-button"
          >
            下载全部报告
          </button>
        </div>
      </ReportHeading>

      {wordError && (
        <div role="alert" className="callout is-danger mb-4">
          <AlertCircle className="callout-icon" size={16} aria-hidden="true" />
          <div className="callout-body">{wordError}</div>
        </div>
      )}

      <div role="tablist" aria-label="标书内容分类" className="sub-tabs sub-tabs-standalone">
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'draft'}
          className="sub-tab"
          onClick={() => setTab('draft')}
        >
          <span>技术方案初稿</span>
          <span className="sub-tab-count">{result.solution.sections.length} 章</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'tables'}
          className="sub-tab"
          onClick={() => setTab('tables')}
        >
          <span>商务与响应表</span>
          <span className="sub-tab-count">{totalTableRows} 项</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === 'preview'}
          className="sub-tab"
          onClick={() => setTab('preview')}
        >
          <span>报告预览</span>
          <span className="sub-tab-count">{result.reports.files.length} 份</span>
        </button>
      </div>

      {tab === 'draft' && (
        <div className="writer-layout">
          {result.solution.sections.length > 1 && (
            <nav className="writer-outline" aria-labelledby="writer-outline-heading">
              <h2 id="writer-outline-heading">章节目录</h2>
              <select
                className="writer-chapter-select"
                aria-labelledby="writer-outline-heading"
                value=""
                onChange={(event) => {
                  if (event.target.value !== '') jumpToChapter(Number(event.target.value));
                }}
              >
                <option value="">跳转到章节</option>
                {result.solution.sections.map((section, i) => (
                  <option key={i} value={i}>
                    {section.title}
                  </option>
                ))}
              </select>
              <ol>
                {result.solution.sections.map((section, i) => (
                  <li key={i}>
                    <button type="button" onClick={() => jumpToChapter(i)}>
                      {section.title}
                    </button>
                  </li>
                ))}
              </ol>
            </nav>
          )}
          <section className="panel-flush writer-paper">
            <div className="panel-head">
              <h2>技术方案初稿</h2>
              <span className="badge badge-neutral">
                {result.solution.sections.length} 章 · 约 {result.solution.total_words} 字
              </span>
            </div>
            <div className="writer-chapters">
              {result.solution.sections.map((s, i) => (
                <div key={i} className="writer-section">
                  <h3 id={`draft-chapter-${i}`} tabIndex={-1}>
                    {s.title}
                  </h3>
                  <p className="whitespace-pre-line">{s.content}</p>
                  {s.needs_review && <span className="badge badge-medium">需人工确认</span>}
                </div>
              ))}
            </div>
          </section>
        </div>
      )}

      {tab === 'tables' && (
        <>
          <section className="panel-flush report-section">
            <div className="panel-head">
              <h2>商务响应</h2>
              <span className="badge badge-neutral">{result.business_response.items.length} 项</span>
            </div>
            <div className="overflow-x-auto">
              <table role="table" aria-label="商务条款响应" className="report-table">
                <thead role="rowgroup">
                  <tr role="row">
                    <th role="columnheader" className="text-left">条款</th>
                    <th role="columnheader" className="text-left">要求</th>
                    <th role="columnheader" className="text-left">响应</th>
                  </tr>
                </thead>
                <tbody role="rowgroup">
                  {result.business_response.items.map((item, i) => (
                    <tr role="row" key={i}>
                      <td role="cell" className="col-nowrap font-semibold text-[#0F172A]">{item.clause}</td>
                      <td role="cell" data-label="要求">{item.requirement}</td>
                      <td role="cell" data-label="响应">{item.response}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="panel-flush report-section">
            <div className="panel-head">
              <h2>技术响应表</h2>
              <Link className="text-xs font-semibold text-[#1E4B8F] hover:underline" to="/responses">
                分派核验与 Excel 导出
              </Link>
            </div>
            <ResponseTableComp rows={result.response_tables.technical_response} />
          </section>

          {result.response_tables.business_response.length > 0 && (
            <section className="panel-flush report-section">
              <div className="panel-head">
                <h2>商务响应表</h2>
              </div>
              <ResponseTableComp rows={result.response_tables.business_response} />
            </section>
          )}
        </>
      )}

      {tab === 'preview' && (
        <section className="report-section">
          <ReportViewer reports={result.reports.files} onExport={download} />
        </section>
      )}

      <p className="report-note-inline">
        <Info size={14} aria-hidden="true" />
        <span>标书内容为AI辅助生成初稿，需人工确认和完善。不确定内容已标注"需人工确认"。</span>
      </p>
    </div>
  );
}
