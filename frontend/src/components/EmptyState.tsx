import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Loader2 } from 'lucide-react';
import { api } from '../api/client';
import { setStoredAnalysisResult } from '../utils/storage';

export type EmptyVariant = 'risk' | 'strategy' | 'document' | 'compliance' | 'default';

export interface EmptyHighlight {
  title: string;
  desc: string;
}

interface EmptyStateProps {
  title?: string;
  description?: string;
  variant?: EmptyVariant;
  highlights?: EmptyHighlight[];
}

function EmptyIllustration({ variant }: { variant: EmptyVariant }) {
  if (variant === 'risk') {
    return (
      <svg className="report-empty-art" viewBox="0 0 56 56" fill="none" aria-hidden="true">
        <rect x="4" y="4" width="48" height="48" rx="12" fill="#F8FAFC" stroke="#E2E8F0" />
        <path
          d="M28 13l12 4.5v9.8c0 7.7-5.1 13.7-12 16.2-6.9-2.5-12-8.5-12-16.2v-9.8L28 13z"
          fill="#EDF3FC"
          stroke="#1E4B8F"
          strokeWidth="1.5"
          strokeLinejoin="round"
        />
        <path d="M28 21.5v7.5" stroke="#B42318" strokeWidth="1.75" strokeLinecap="round" />
        <circle cx="28" cy="33" r="1.25" fill="#B42318" />
      </svg>
    );
  }
  if (variant === 'strategy') {
    return (
      <svg className="report-empty-art" viewBox="0 0 56 56" fill="none" aria-hidden="true">
        <rect x="4" y="4" width="48" height="48" rx="12" fill="#F8FAFC" stroke="#E2E8F0" />
        <circle cx="28" cy="28" r="14" fill="#EDF3FC" stroke="#1E4B8F" strokeWidth="1.5" />
        <path d="M28 16.5v2.2M28 37.3v2.2M16.5 28h2.2M37.3 28h2.2" stroke="#1E4B8F" strokeWidth="1.35" strokeLinecap="round" />
        <path
          d="M33.2 22.8l-3.1 7.3-7.3 3.1 3.1-7.3 7.3-3.1z"
          fill="#FFFFFF"
          stroke="#1E4B8F"
          strokeWidth="1.5"
          strokeLinejoin="round"
        />
        <path d="M33.2 22.8l-3.1 7.3-4.2-4.2 7.3-3.1z" fill="#1E4B8F" />
      </svg>
    );
  }
  if (variant === 'document') {
    return (
      <svg className="report-empty-art" viewBox="0 0 56 56" fill="none" aria-hidden="true">
        <rect x="4" y="4" width="48" height="48" rx="12" fill="#F8FAFC" stroke="#E2E8F0" />
        <rect x="19" y="13" width="21" height="27" rx="3" fill="#EDF3FC" stroke="#9EC0ED" strokeWidth="1.3" />
        <rect x="15" y="16" width="21" height="27" rx="3" fill="#FFFFFF" stroke="#1E4B8F" strokeWidth="1.5" />
        <path d="M20 22h11M20 27h11M20 32h7" stroke="#1E4B8F" strokeWidth="1.4" strokeLinecap="round" />
        <path
          d="M32.5 39.5l8.8-8.8a2.1 2.1 0 0 1 3 3l-8.8 8.8-4 .9.9-3.9z"
          fill="#EDF3FC"
          stroke="#1E4B8F"
          strokeWidth="1.4"
          strokeLinejoin="round"
        />
      </svg>
    );
  }
  if (variant === 'compliance') {
    return (
      <svg className="report-empty-art" viewBox="0 0 56 56" fill="none" aria-hidden="true">
        <rect x="4" y="4" width="48" height="48" rx="12" fill="#F8FAFC" stroke="#E2E8F0" />
        <path d="M28 15v24M21 39h14M17 20.5h22" stroke="#1E4B8F" strokeWidth="1.5" strokeLinecap="round" />
        <path
          d="M17 20.5l-4 8.5h8l-4-8.5zM39 20.5l-4 8.5h8l-4-8.5z"
          fill="#EDF3FC"
          stroke="#1E4B8F"
          strokeWidth="1.4"
          strokeLinejoin="round"
        />
        <circle cx="40" cy="38" r="6" fill="#ECFDF3" stroke="#067647" strokeWidth="1.4" />
        <path d="M37.5 38l1.7 1.7 3.3-3.3" stroke="#067647" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  }
  return (
    <svg className="report-empty-art" viewBox="0 0 56 56" fill="none" aria-hidden="true">
      <rect x="4" y="4" width="48" height="48" rx="12" fill="#F8FAFC" stroke="#E2E8F0" />
      <rect x="14" y="14" width="12" height="12" rx="3" fill="#EDF3FC" stroke="#1E4B8F" strokeWidth="1.5" />
      <rect x="30" y="14" width="12" height="12" rx="3" fill="#FFFFFF" stroke="#1E4B8F" strokeWidth="1.5" />
      <rect x="14" y="30" width="12" height="12" rx="3" fill="#FFFFFF" stroke="#1E4B8F" strokeWidth="1.5" />
      <rect x="30" y="30" width="12" height="12" rx="3" fill="#EDF3FC" stroke="#1E4B8F" strokeWidth="1.5" />
    </svg>
  );
}

export default function EmptyState({
  title = '暂无分析结果',
  description = '选择示例项目或上传招标文件后开始分析。',
  variant = 'default',
  highlights,
}: EmptyStateProps) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const loadSample = async () => {
    if (loading) return;
    setLoading(true);
    setError('');
    try {
      const analysis = await api.analyzeTender('sample_001');
      setStoredAnalysisResult(analysis);
    } catch (e) {
      setError(e instanceof Error ? e.message : '示例加载失败，请稍后重试。');
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="report-empty">
      <EmptyIllustration variant={variant} />
      <h2>{title}</h2>
      <p>{description}</p>
      {highlights && highlights.length > 0 && (
        <ul className="report-empty-highlights" aria-label="本页分析输出预览">
          {highlights.map((item) => (
            <li key={item.title}>
              <strong>{item.title}</strong>
              <span>{item.desc}</span>
            </li>
          ))}
        </ul>
      )}
      {error && (
        <p role="alert" className="text-xs text-[#B42318] mt-3">
          {error}
        </p>
      )}
      <div className="report-empty-actions">
        <Link to="/analysis" className="ws-button primary">前往招标分析</Link>
        <button type="button" className="ws-button" onClick={loadSample} disabled={loading}>
          {loading && <Loader2 size={14} className="animate-spin" aria-hidden="true" />}
          {loading ? '加载示例中…' : '加载示例项目'}
        </button>
      </div>
    </section>
  );
}
