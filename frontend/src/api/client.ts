import { fetchWorkspace } from './network';
// BidPilot API 客户端
import type { AnalysisResult, SampleTender, HealthResult } from '../types';
import { headers, session } from './session';
import { getMockAnalysisResult, mockHealth, mockSampleTenders } from './mockData';

export const API_BASE = import.meta.env.VITE_API_BASE_URL || (import.meta.env.DEV ? '/api' : '');
export const USE_STATIC_MOCK = API_BASE === '';

function mockRequest<T>(url: string, options?: RequestInit): T | null {
  if (url === '/health') return mockHealth as T;
  if (url === '/sample-tenders') return mockSampleTenders as T;

  if (url === '/tenders/analyze' && options?.body) {
    const body = JSON.parse(String(options.body)) as { tender_id?: string };
    return getMockAnalysisResult(body.tender_id || '') as T;
  }

  if (url === '/export/markdown') {
    return { status: 'ok', files: [] } as T;
  }

  return null;
}

async function readResponse<T>(response: Response): Promise<T> {
  if (response.ok) return response.json();
  const body = await response.json().catch(() => null);
  throw new Error(
    typeof body?.detail === 'string' ? body.detail : `请求失败（${response.status}），请稍后重试。`,
  );
}

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  if (USE_STATIC_MOCK) {
    const fallback = mockRequest<T>(url, options);
    if (fallback) return fallback;
  }

  const resp = await fetchWorkspace(`${API_BASE}${url}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...headers(), ...options?.headers },
  });
  return readResponse<T>(resp);
}

export interface AnalysisJob {
  id: string;
  tender_id: string;
  state: 'queued' | 'running' | 'done' | 'failed';
  result_id: string;
  message: string;
  filename?: string;
}

async function waitForResult(jobId: string, signal?: AbortSignal): Promise<AnalysisResult> {
  for (;;) {
    const state = await request<AnalysisJob>('/tenders/analysis-jobs/' + encodeURIComponent(jobId), {
      signal,
      cache: 'no-store',
    });
    if (state.state === 'done')
      return request<AnalysisResult>('/tenders/analyses/' + encodeURIComponent(state.result_id), {
        signal,
        cache: 'no-store',
      });
    if (state.state === 'failed') throw new Error(state.message || '分析失败，请重试。');
    await new Promise<void>((resolve, reject) => {
      function aborted() {
        clearTimeout(timer);
        reject(new DOMException('已离开页面', 'AbortError'));
      }
      const timer = setTimeout(() => {
        signal?.removeEventListener('abort', aborted);
        resolve();
      }, 1000);
      if (signal?.aborted) aborted();
      else signal?.addEventListener('abort', aborted, { once: true });
    });
  }
}

export const api = {
  health: () => request<HealthResult>('/health'),

  listSampleTenders: () => request<SampleTender[]>('/sample-tenders'),

  analyzeTender: async (tenderId: string, signal?: AbortSignal, localOnly = tenderId.startsWith('upload_')) => {
    const body = JSON.stringify({ tender_id: tenderId, local_only: localOnly });
    if (!USE_STATIC_MOCK && session()) {
      const pending = await request<{ job: string }>('/tenders/analyze', {
        method: 'POST',
        headers: { Prefer: 'respond-async' },
        body,
        signal,
      });
      return waitForResult(pending.job, signal);
    }
    return request<AnalysisResult>('/tenders/analyze', { method: 'POST', body, signal });
  },
  analysisJobs: () => request<AnalysisJob[]>('/tenders/analysis-jobs', { cache: 'no-store' }),
  waitForResult,

  uploadTender: async (file: File, signal?: AbortSignal) => {
    if (USE_STATIC_MOCK) throw new Error('静态演示仅支持示例项目，上传文件需要连接分析服务。');

    const formData = new FormData();
    formData.append('file', file);
    const resp = await fetchWorkspace(`${API_BASE}/tenders/upload`, {
      method: 'POST',
      body: formData,
      headers: headers(),
      signal,
    });
    return readResponse<{ tender_id: string; file_name: string }>(resp);
  },

  history: () =>
    request<{ id: string; tender_id: string; title: string; created: string }[]>('/tenders/analyses'),
  loadAnalysis: (id: string, signal?: AbortSignal) =>
    request<AnalysisResult>('/tenders/analyses/' + encodeURIComponent(id), { signal, cache: 'no-store' }),

  generateSolution: (taskId: string, tenderId: string = '') =>
    request('/bid/solution', {
      method: 'POST',
      body: JSON.stringify({ task_id: taskId, tender_id: tenderId }),
    }),

  generateResponseTable: (taskId: string, tenderId: string = '') =>
    request('/bid/response-table', {
      method: 'POST',
      body: JSON.stringify({ task_id: taskId, tender_id: tenderId }),
    }),

  complianceCheck: (taskId: string, tenderId: string = '') =>
    request('/bid/compliance-check', {
      method: 'POST',
      body: JSON.stringify({ task_id: taskId, tender_id: tenderId }),
    }),

  exportMarkdown: (taskId: string, reportType: string = 'all') =>
    request('/export/markdown', {
      method: 'POST',
      body: JSON.stringify({ task_id: taskId, report_type: reportType }),
    }),

  exportDocx: async (taskId: string, tenderId: string = '') => {
    const response = await fetchWorkspace(`${API_BASE}/export/docx`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...headers() },
      body: JSON.stringify({ task_id: taskId, tender_id: tenderId, report_type: 'all' }),
      cache: 'no-store',
    });
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      throw new Error(
        typeof body?.detail === 'string' ? body.detail : 'Word 导出失败，请重试。',
      );
    }
    return response.blob();
  },
};
