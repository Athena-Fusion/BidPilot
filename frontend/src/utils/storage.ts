import type { AnalysisResult } from '../types';

const STORAGE_KEY = 'bidpilot_result';
const CHECKLIST_KEY = 'bidpilot_checklists';
let current: AnalysisResult | null = null;

export function getStoredAnalysisResult(): AnalysisResult | null {
  if (current) return current;
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (raw) {
      const data = JSON.parse(raw);
      if (data?.task_id && data.basic_info && data.compliance && data.strategy && data.response_tables &&
          Array.isArray(data.requirements) && Array.isArray(data.scoring?.items) && Array.isArray(data.risks) &&
          Array.isArray(data.solution?.sections) && Array.isArray(data.business_response?.items) &&
          Array.isArray(data.reports?.files) && Array.isArray(data.agent_trace)) current = data;
    }
  } catch {
    // Storage can be unavailable in private or quota-limited environments.
  }
  return current;
}

export function setStoredAnalysisResult(result: AnalysisResult): boolean {
  current = result;
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(result));
    window.dispatchEvent(new Event('bidpilot:analysis-changed'));
    return true;
  } catch {
    try { sessionStorage.removeItem(STORAGE_KEY); } catch { /* storage unavailable */ }
    window.dispatchEvent(new Event('bidpilot:analysis-changed'));
    return false;
  }
}

export function clearStoredAnalysisResult() {
  current = null;
  try {
    sessionStorage.removeItem(STORAGE_KEY);
    sessionStorage.removeItem(CHECKLIST_KEY);
  } catch { /* Memory was already cleared. */ }
  window.dispatchEvent(new Event('bidpilot:analysis-changed'));
}

function materialChecklists(): Record<string, number[]> {
  const raw = JSON.parse(sessionStorage.getItem(CHECKLIST_KEY) || '{}');
  return raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
}

export function checkedMaterials(task: string): number[] {
  try {
    const values = materialChecklists()[task];
    return Array.isArray(values) ? values.filter(Number.isInteger) : [];
  } catch { return []; }
}

export function storeCheckedMaterials(task: string, values: number[]) {
  try {
    sessionStorage.setItem(CHECKLIST_KEY, JSON.stringify({ ...materialChecklists(), [task]: values }));
    return true;
  } catch { return false; }
}
