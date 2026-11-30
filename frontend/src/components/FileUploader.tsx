import React, { useRef, useState } from 'react';
import { Upload } from 'lucide-react';

interface FileUploaderProps {
  onFileSelect: (file: File) => void;
  onValidationError?: (message: string) => void;
  disabled?: boolean;
  accept?: string;
  maxSizeBytes?: number;
  compact?: boolean;
}

export default function FileUploader({
  onFileSelect,
  onValidationError,
  disabled = false,
  accept = '.txt,.md,.docx,.pdf',
  maxSizeBytes = 50 * 1024 * 1024,
  compact = false,
}: FileUploaderProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const maxMb = Math.floor(maxSizeBytes / 1024 / 1024);

  const validateAndSelect = (file: File) => {
    if (disabled) return;
    if (!file.size) {
      onValidationError?.('文件为空，请重新选择。');
      return;
    }
    const extension = `.${file.name.split('.').pop()?.toLowerCase() || ''}`;
    const acceptedExtensions = accept.split(',').map((item) => item.trim().toLowerCase());
    if (!acceptedExtensions.includes(extension)) {
      onValidationError?.('仅支持 .txt、.md、.docx、.pdf 格式的招标文件');
      return;
    }
    if (file.size > maxSizeBytes) {
      onValidationError?.(`文件不能超过 ${maxMb} MB`);
      return;
    }
    onFileSelect(file);
  };

  const handleChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) validateAndSelect(file);
    e.target.value = '';
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) validateAndSelect(file);
  };

  return (
    <>
      <input ref={inputRef} type="file" accept={accept} disabled={disabled} onChange={handleChange} hidden />
      <button
        disabled={disabled}
        type="button"
        className={`analysis-upload${compact ? ' analysis-upload-compact' : ''}`}
        data-dragging={dragging}
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          if (!disabled && !dragging) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        <span className="analysis-upload-icon" aria-hidden="true">
          <Upload size={compact ? 14 : 17} />
        </span>
        <span>
          <strong>上传招标文件</strong>
          <small>{compact ? `TXT / MD / DOCX / PDF ≤ ${maxMb} MB` : `支持拖放。TXT、MD、DOCX、PDF，最大 ${maxMb} MB`}</small>
        </span>
      </button>
    </>
  );
}
