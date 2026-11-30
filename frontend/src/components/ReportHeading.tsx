import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { FolderOpen } from 'lucide-react';

export default function ReportHeading({
  title,
  project,
  children,
}: {
  title: string;
  project?: { tender_name: string; tender_id: string } | null;
  children?: ReactNode;
}) {
  return (
    <header className="report-header">
      <div className="page-head">
        <div>
          <h1>{title}</h1>
          {project && (
            <Link className="report-project" to="/analysis" state={{ tenderId: project.tender_id }}>
              <FolderOpen size={14} aria-hidden="true" />
              <span>{project.tender_name}</span>
            </Link>
          )}
        </div>
        {children}
      </div>
    </header>
  );
}
