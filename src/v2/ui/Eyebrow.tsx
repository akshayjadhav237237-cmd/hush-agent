import React from 'react';

interface EyebrowProps {
  label: string;
  className?: string;
}

export const Eyebrow: React.FC<EyebrowProps> = ({ label, className = '' }) => {
  const clean = label.replace(/^\[|\]$/g, '').trim();
  return (
    <div
      className={`inline-flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.18em] text-[var(--v2-muted)] ${className}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-[var(--v2-accent)] shrink-0" aria-hidden="true" />
      <span>{clean}</span>
    </div>
  );
};
