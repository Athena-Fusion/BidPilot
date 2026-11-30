import { useEffect, useMemo, useState } from 'react';
import { rankEvidence } from '../utils/evidenceRank';
import { downloadBid, getBidDocument } from '../api/worksheets';
import type { BidDocument, Review, Worksheet } from '../utils/worksheet';

export default function BidEvidence({
  sheet,
  review,
  onChange,
  readOnly,
  clue,
}: {
  sheet: Worksheet;
  review: Review;
  onChange: (r: Review) => void;
  readOnly: boolean;
  clue: string;
}) {
  const [query, setQuery] = useState('');
  const [page, setPage] = useState(0);
  const [docs, setDocs] = useState<Record<number, BidDocument>>({});
  const [error, setError] = useState('');
  const [downloadError, setDownloadError] = useState('');
  const [retry, setRetry] = useState(0);
  const latest = sheet.documents?.[0]?.revision ?? 0;
  const evidence = review.evidence || [];
  const versions = [...new Set([latest, ...evidence.map((e) => e.revision)].filter(Boolean))].join(',');
  useEffect(() => {
    let current = true;
    setError('');
    Promise.all(
      versions
        .split(',')
        .filter(Boolean)
        .map((v) => getBidDocument(sheet.id, Number(v))),
    )
      .then((data) => {
        if (current) setDocs(Object.fromEntries(data.map((d) => [d.revision, d])));
      })
      .catch((e) => {
        if (current) setError(e instanceof Error ? e.message : '成稿读取失败。');
      });
    return () => {
      current = false;
    };
  }, [sheet.id, versions, retry]);
  const blocks = docs[latest]?.blocks;
  const suggested = useMemo(() => rankEvidence(clue, blocks || []), [clue, blocks]);
  const candidates = useMemo(() => {
    const items = (blocks || []).map((b, i) => ({ b, i }));
    const term = query.trim().toLowerCase().replace(/\s+/g, '');
    if (term)
      return items.filter(({ b }) =>
        [b.location, b.text, b.volume_name || ''].join('').toLowerCase().replace(/\s+/g, '').includes(term),
      );
    return [...suggested.map((i) => items[i]), ...items.filter((item) => !suggested.includes(item.i))];
  }, [blocks, query, suggested]);
  const size = 5;
  const visiblePage = Math.min(page, Math.max(0, Math.ceil(candidates.length / size) - 1));
  return (
    <section className="ws-evidence" aria-label="投标成稿佐证">
      <h3>投标成稿佐证</h3>
      {evidence.map((ref) => {
        const doc = docs[ref.revision],
          block = doc?.blocks[ref.block];
        return (
          <div className="ws-evidence-item" key={ref.revision + '-' + ref.block}>
            <strong>
              V{ref.revision} · {block?.volume_name && block.volume_name + ' · '}
              {block?.location || (error ? '位置暂不可用' : '正在读取位置…')}
              {ref.revision !== latest ? ' · 旧版需复核' : ''}
            </strong>
            <p>{block?.text}</p>
            <div className="ws-actions">
              {doc && (
                <button
                  type="button"
                  className="ws-text"
                  onClick={async () => {
                    setDownloadError('');
                    try {
                      await downloadBid(
                      sheet.id,
                      ref.revision,
                      block?.volume_name || doc.filename,
                      block?.volume,
                      );
                    } catch {
                      setDownloadError('原件下载失败，请再次点击下载。');
                    }
                  }}
                >
                  {block?.volume ? '下载此分册' : '下载该版原件'}
                </button>
              )}
              {!readOnly && (
                <button
                  type="button"
                  className="ws-text"
                  onClick={() => onChange({ ...review, evidence: evidence.filter((e) => e !== ref) })}
                >
                  移除此处佐证
                </button>
              )}
            </div>
          </div>
        );
      })}
      {error && (
        <p className="ws-error" role="alert">
          {error}{' '}
          <button type="button" onClick={() => setRetry((x) => x + 1)}>
            重试
          </button>
        </p>
      )}
      {downloadError && <p className="ws-error" role="alert">{downloadError}</p>}
      {!readOnly && !!latest && (
        <details>
          <summary>选取当前成稿中的佐证</summary>
          <label>
            搜索成稿内容或位置
            <input
              value={query}
              onChange={(e) => {
                setPage(0);
                setQuery(e.target.value);
              }}
            />
          </label>
          {!blocks && !error && <p role="status" className="ws-muted">正在读取成稿…</p>}
          {candidates.slice(visiblePage * size, (visiblePage + 1) * size).map(({ b, i }) => (
            <div className="ws-evidence-item" key={i}>
              <strong>
                {!query && suggested.includes(i) && '条款匹配候选 · '}
                {b.volume_name && b.volume_name + ' · '}
                {b.location}
              </strong>
              <p>{b.text}</p>
              <button
                type="button"
                className="ws-text"
                disabled={
                  evidence.some((e) => e.revision === latest && e.block === i) || evidence.length >= 50
                }
                onClick={() =>
                  onChange({
                    ...review,
                    exemption: '',
                    evidence: [...evidence, { revision: latest, block: i }],
                  })
                }
              >
                关联此处
              </button>
            </div>
          ))}
          {blocks && !candidates.length && <p role="status" className="ws-muted">未找到匹配的成稿文字。</p>}
          {candidates.length > size && (
            <div className="ws-actions">
              <button type="button" disabled={!visiblePage} onClick={() => setPage(visiblePage - 1)}>
                上一组
              </button>
              <span>
                {visiblePage + 1} / {Math.ceil(candidates.length / size)}
              </span>
              <button
                type="button"
                disabled={(visiblePage + 1) * size >= candidates.length}
                onClick={() => setPage(visiblePage + 1)}
              >
                下一组
              </button>
            </div>
          )}
        </details>
      )}
      {!latest && <p className="ws-muted">项目尚未上传投标成稿。</p>}
      {!evidence.length && (
        <label>
          无需成稿佐证的理由
          <input
            maxLength={500}
            value={review.exemption || ''}
            readOnly={readOnly}
            placeholder="例如，本条仅记录开标时间"
            onChange={(e) => onChange({ ...review, exemption: e.target.value })}
          />
        </label>
      )}
    </section>
  );
}
