import { clearStoredAnalysisResult } from '../utils/storage';
import { fetchWorkspace } from './network';
const scope = 'bidpilot:member:' + (import.meta.env.VITE_API_BASE_URL || location.origin);

export function session(): { name: string; key: string } | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(scope) || 'null');
    return typeof value?.key === 'string' && typeof value?.name === 'string' ? value : null;
  } catch {
    return null;
  }
}

export function headers(): Record<string, string> {
  const current = session();
  return current ? { Authorization: 'Bearer ' + current.key } : {};
}

export function endSession() {
  sessionStorage.removeItem(scope);
  clearStoredAnalysisResult();
}

export class InvalidMemberKey extends Error {}

export async function login(base: string, key: string, signal?: AbortSignal) {
  const response = await fetchWorkspace(base + '/workspace/me', {
    signal,
    headers: { Authorization: 'Bearer ' + key },
    cache: 'no-store',
  });
  if (response.status === 401) throw new InvalidMemberKey('密钥无效或已撤销，请联系工作区管理员。');
  if (!response.ok) throw new Error('无法连接工作区，请稍后再试。');
  const data = await response.json();
  if (signal?.aborted) return;
  endSession();
  sessionStorage.setItem(scope, JSON.stringify({ key, name: data.name }));
}
