import React from 'react';

export const Card: React.FC<React.PropsWithChildren<{ title?: string; right?: React.ReactNode; className?: string }>> = ({
  title,
  right,
  className = '',
  children,
}) => (
  <section className={`rounded-2xl border border-border-subtle bg-surface p-5 ${className}`}>
    {(title || right) && (
      <header className="mb-4 flex items-center justify-between gap-3">
        {title && <h2 className="section-label">{title}</h2>}
        {right}
      </header>
    )}
    {children}
  </section>
);

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { tone?: 'primary' | 'ghost' | 'danger' };
export const Button: React.FC<BtnProps> = ({ tone = 'ghost', className = '', ...p }) => {
  const tones = {
    primary: 'bg-accent text-accent-contrast hover:opacity-90',
    ghost: 'border border-border-subtle text-text hover:bg-surface-2',
    danger: 'bg-danger text-black hover:opacity-90',
  };
  return (
    <button
      {...p}
      className={`rounded-xl px-4 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${tones[tone]} ${className}`}
    />
  );
};

export const Toggle: React.FC<{ checked: boolean; onChange: (v: boolean) => void; label: string }> = ({
  checked,
  onChange,
  label,
}) => (
  <button
    type="button"
    role="switch"
    aria-checked={checked}
    aria-label={label}
    onClick={() => onChange(!checked)}
    className={`relative h-6 w-11 shrink-0 rounded-full transition ${checked ? 'bg-accent' : 'bg-surface-2 border border-border-subtle'}`}
  >
    <span
      className={`absolute top-0.5 h-5 w-5 rounded-full transition-all ${checked ? 'left-[22px] bg-black' : 'left-0.5 bg-text-muted'}`}
    />
  </button>
);

export const inputCls =
  'w-full rounded-xl border border-border-subtle bg-bg px-3 py-2 text-sm text-text placeholder:text-text-muted focus:border-accent focus:outline-none';

export const Field: React.FC<React.PropsWithChildren<{ label: string; hint?: string }>> = ({ label, hint, children }) => (
  <label className="block space-y-1.5">
    <span className="text-sm text-text">{label}</span>
    {children}
    {hint && <span className="block text-xs text-text-muted">{hint}</span>}
  </label>
);

export const Notice: React.FC<{ tone: 'error' | 'ok'; children: React.ReactNode }> = ({ tone, children }) => (
  <p
    role={tone === 'error' ? 'alert' : 'status'}
    className={`rounded-xl border px-3 py-2 text-sm ${tone === 'error' ? 'border-danger/40 text-danger' : 'border-accent/40 text-accent'}`}
  >
    {children}
  </p>
);
