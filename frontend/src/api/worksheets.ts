import { fetchWorkspace } from './network';
import { API_BASE, USE_STATIC_MOCK } from './client';
import { headers, session } from './session';
import { mockSampleTenders } from './mockData';
import type { AnalysisResult } from '../types';
import { emptyReview, type Review, type Worksheet, type BidDocument, type ImportJob, type Role } from '../utils/worksheet';

interface Recent {
  id: string;
  title: string;
  tender_id: string;
}
const prefix = 'bidpilot:sheet:' + (API_BASE || 'static') + ':';

export function recentSheets(): Recent[] {
  try {
    return Object.keys(localStorage)
      .filter((k) => k.startsWith(prefix))
      .flatMap((k) => {
        try {
          const entry = JSON.parse(localStorage.getItem(k) || 'null');
          return entry?.id && entry.title && entry.tender_id ? [entry] : [];
        } catch {
          return [];
        }
      });
  } catch {
    return [];
  }
}

export function remember({ id, title, tender_id }: Recent): void {
  if (session() && !USE_STATIC_MOCK && !id.startsWith('demo-')) return;
  try {
    localStorage.setItem(prefix + id, JSON.stringify({ id, title, tender_id }));
  } catch {
    /* The project URL remains usable. */
  }
}

export class SheetError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function service<T>(path: string, payload?: unknown, method = 'PUT'): Promise<T> {
  const response = await fetchWorkspace(
    API_BASE + '/worksheets' + (path ? '/'+path : ''),
    payload === undefined
      ? { cache: 'no-store', headers: headers() }
      : {
          method,
          headers: { 'Content-Type': 'application/json', ...headers() },
          body: JSON.stringify(payload),
        },
  );
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new SheetError(
      typeof data.detail === 'string' ? data.detail : '请求失败，请重试。',
      response.status,
    );
  }
  return response.json();
}

const samples = import.meta.glob<string>('../../../backend/data/sample_tenders/*.md', {
  query: '?raw',
  import: 'default',
});

async function staticSource(tenderId: string) {
  const sample = mockSampleTenders.find((s) => s.id === tenderId);
  if (!sample) throw new Error('静态演示仅支持内置样例。');
  return {
    filename: sample.file_name,
    text: await samples['../../../backend/data/sample_tenders/' + sample.file_name](),
  };
}

// An IndexedDB write transaction serializes edits from different tabs in the static demo.
async function localSheet(id: string, change?: (current?: Worksheet) => Worksheet): Promise<Worksheet> {
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    const open = indexedDB.open('bidpilot-worksheets', 1);
    open.onupgradeneeded = () => open.result.createObjectStore('sheets', { keyPath: 'id' });
    open.onsuccess = () => resolve(open.result);
    open.onerror = () => reject(open.error);
  });
  try {
    return await new Promise<Worksheet>((resolve, reject) => {
      const tx = db.transaction('sheets', change ? 'readwrite' : 'readonly');
      const store = tx.objectStore('sheets');
      const get = store.get(id);
      let result: Worksheet;
      tx.oncomplete = () => resolve(result);
      tx.onabort = () => reject(tx.error || new Error('保存失败，请重试。'));
      get.onsuccess = () => {
        try {
          result = change ? change(get.result) : get.result;
          if (!result) throw new SheetError('本浏览器未保存这份演示响应表。', 404);
          if (change) store.put(result);
        } catch (error) {
          reject(error);
          tx.abort();
        }
      };
    });
  } finally {
    db.close();
  }
}

export async function createSheet(result: AnalysisResult, id: string): Promise<Worksheet> {
  const title =
    result.tender_name && result.tender_name !== '需人工确认'
      ? result.tender_name
      : result.source_file_name || result.tender_id;
  if (!USE_STATIC_MOCK && session())
    return service(id, { tender_id: result.tender_id, title, filename: result.source_file_name || '' });
  return demoSheet('demo-' + result.tender_id, result.tender_id);
}

async function demoSheet(id: string, tenderId: string): Promise<Worksheet> {
  const { filename, text } = await staticSource(tenderId);
  const title = mockSampleTenders.find((s) => s.id === tenderId)!.name;
  const blocks = text
    .split(/\r\n|\r|\n/)
    .flatMap((line, i) => (line.trim() ? [{ location: `第 ${i + 1} 行`, text: line }] : []));
  return localSheet(
    id,
    (existing) =>
      existing ?? { id, tender_id: tenderId, title, filename, blocks, originalText: text, reviews: {} },
  );
}

export async function readSheet(id: string): Promise<Worksheet> {
  if (id.startsWith('demo-sample_')) return demoSheet(id, id.slice(5));
  if (USE_STATIC_MOCK) return localSheet(id);
  const value = await service<Worksheet | { demo_sample: string }>(id);
  if ('demo_sample' in value) return demoSheet('demo-' + value.demo_sample, value.demo_sample);
  return value;
}

export async function projectList(): Promise<Recent[]> {
  if (!USE_STATIC_MOCK && session()) return service('');
  return recentSheets().filter((item) => USE_STATIC_MOCK || item.id.startsWith('demo-'));
}

export async function saveRow(id: string, row: number, review: Review): Promise<Review> {
  if (!USE_STATIC_MOCK && !id.startsWith('demo-')) return service(id + '/rows/' + row, review);
  const sheet = await localSheet(id, (existing) => {
    if (!existing?.blocks[row]) throw new Error('未找到对应的原文。');
    const current = existing.reviews[row] || emptyReview;
    if (current.version !== review.version) throw new SheetError('记录已更新，请核对最新内容。', 409);
    return {
      ...existing,
      reviews: { ...existing.reviews, [row]: { ...review, version: review.version + 1 } },
    };
  });
  return sheet.reviews[row];
}

export async function downloadSource(sheet: Worksheet, supplement?: number) {
  if (USE_STATIC_MOCK || sheet.id.startsWith('demo-')) {
    const text = sheet.originalText ?? (await staticSource(sheet.tender_id)).text;
    downloadBlob(new Blob([text], { type: 'text/markdown;charset=utf-8' }), sheet.filename);
  } else {
    const response = await fetchWorkspace(
      API_BASE + '/worksheets/' + sheet.id + (supplement ? '/supplements/' + supplement : '') + '/original',
      { headers: headers(), cache: 'no-store' },
    );
    if (!response.ok) throw new Error('无法下载原文件，请重试。');
    downloadBlob(
      await response.blob(),
      sheet.supplements?.find((s) => s.revision === supplement)?.filename || sheet.filename,
    );
  }
}

export function downloadBlob(data: Blob, name: string) {
  const url = URL.createObjectURL(data);
  const link = document.createElement('a');
  link.href = url;
  link.download = name.replace(/[\\/:*?"<>|]/g, '_');
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export type AuditEvent = {
  id: number;
  created: string;
  actor: string;
  action: string;
  block_id: number | null;
  detail: string;
};
export const getBidDocument = (id: string, revision: number) =>
  service<BidDocument>(id + '/documents/' + revision);
export const auditTrail = (id: string, before?: number) =>
  service<AuditEvent[]>(id + '/audit' + (before ? '?before=' + before : ''));
export const manageMember = (id: string, name: string, role: Role) =>
  service(id + '/members', { name, role });
export const removeMember = (id: string, name: string) =>
  service(id + '/members/' + encodeURIComponent(name), {}, 'DELETE');

export async function uploadBid(
  sheet: Worksheet,
  files: File[],
  kind: 'documents' | 'supplements' = 'documents',
) {
  const form = new FormData();
  for (const file of files) form.append('file', file);
  form.append('base_revision', String(sheet[kind]?.[0]?.revision || 0));
  const response = await fetchWorkspace(API_BASE + '/worksheets/' + sheet.id + '/' + kind, {
    method: 'POST',
    body: form,
    headers: {...headers(),Prefer:'respond-async'},
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === 'string' ? data.detail : '成稿上传失败，请重试。');
  }
}

export async function downloadBid(id: string, revision: number, name: string, volume?: number) {
  const response = await fetchWorkspace(
    API_BASE +
      '/worksheets/' +
      id +
      '/documents/' +
      revision +
      (volume ? '/volumes/' + volume : '') +
      '/original',
    { headers: headers(), cache: 'no-store' },
  );
  if (!response.ok) throw new Error('无法下载该版成稿。');
  downloadBlob(await response.blob(), name);
}

export const importJobs = (id:string) => service<ImportJob[]>(id+'/imports');
