import { useEffect, useState } from 'react';
import type { AnalysisResult } from '../types';

const STORAGE_KEY = 'bidpilot_result';
const CHECKLIST_KEY = 'bidpilot_checklists';
const COMPLIANCE_CHECKLIST_KEY = 'bidpilot_compliance_checklists';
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
    sessionStorage.removeItem(COMPLIANCE_CHECKLIST_KEY);
  } catch { /* Memory was already cleared. */ }
  window.dispatchEvent(new Event('bidpilot:analysis-changed'));
}

export function useAnalysisResult(): AnalysisResult | null {
  const [analysis, setAnalysis] = useState<AnalysisResult | null>(getStoredAnalysisResult);
  useEffect(() => {
    const sync = () => setAnalysis(getStoredAnalysisResult());
    window.addEventListener('bidpilot:analysis-changed', sync);
    window.addEventListener('storage', sync);
    return () => {
      window.removeEventListener('bidpilot:analysis-changed', sync);
      window.removeEventListener('storage', sync);
    };
  }, []);
  return analysis;
}

function checklistMap(storageKey: string): Record<string, number[]> {
  const raw = JSON.parse(sessionStorage.getItem(storageKey) || '{}');
  return raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
}

function readChecklist(storageKey: string, task: string): number[] {
  try {
    const values = checklistMap(storageKey)[task];
    return Array.isArray(values) ? values.filter(Number.isInteger) : [];
  } catch { return []; }
}

function writeChecklist(storageKey: string, task: string, values: number[]): boolean {
  try {
    sessionStorage.setItem(storageKey, JSON.stringify({ ...checklistMap(storageKey), [task]: values }));
    return true;
  } catch { return false; }
}

export function checkedMaterials(task: string): number[] {
  return readChecklist(CHECKLIST_KEY, task);
}

export function storeCheckedMaterials(task: string, values: number[]) {
  return writeChecklist(CHECKLIST_KEY, task, values);
}

export function checkedCompliance(task: string): number[] {
  return readChecklist(COMPLIANCE_CHECKLIST_KEY, task);
}

export function storeCheckedCompliance(task: string, values: number[]) {
  return writeChecklist(COMPLIANCE_CHECKLIST_KEY, task, values);
}
