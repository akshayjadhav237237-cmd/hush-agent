import React from 'react';
import { ArrowRight } from 'lucide-react';

export const Eyebrow: React.FC<{ label: string; className?: string }> = ({ label, className = '' }) => (
  <div className={`section-label ${className}`}>[ {label} ]</div>
);

export const SerifItalic: React.FC<React.PropsWithChildren> = ({ children }) => (
  <span className="font-serif font-normal italic tracking-normal text-accent">{children}</span>
);

export const Card: React.FC<React.PropsWithChildren<{ title?: string; right?: React.ReactNode; className?: string }>> = ({
  title,
  right,
  className = '',
  children,
}) => (
  <section className={`rounded-[28px] border border-border bg-surface p-5 sm:p-6 ${className}`}>
    {(title || right) && (
      <header className="mb-5 flex flex-wrap items-center justify-between gap-3">
        {title && <Eyebrow label={title} />}
        {right}
      </header>
    )}
    {children}
  </section>
);

type BtnProps = React.ButtonHTMLAttributes<HTMLButtonElement> & { tone?: 'primary' | 'ghost' | 'danger' };
export const Button: React.FC<BtnProps> = ({ tone = 'ghost', className = '', children, ...p }) => {
  if (tone === 'primary') {
    return (
      <button
        {...p}
        className={`group inline-flex min-h-11 items-center gap-3 rounded-full bg-text py-1.5 pl-5 pr-1.5 text-sm font-medium text-bg transition hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40 sm:min-h-0 ${className}`}
      >
        {children}
        <span className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-bg text-text transition-transform group-hover:translate-x-0.5">
          <ArrowRight className="h-3.5 w-3.5" aria-hidden />
        </span>
      </button>
    );
  }
  const tones = {
    ghost: 'border border-border-strong bg-[var(--ghost-bg)] text-text hover:bg-[var(--ghost-hover)]',
    danger: 'border border-danger/50 text-danger hover:bg-danger/10',
  };
  return (
    <button
      {...p}
      className={`min-h-11 rounded-full px-4 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-40 sm:min-h-0 ${tones[tone]} ${className}`}
    >
      {children}
    </button>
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
    className={`relative h-6 w-11 shrink-0 rounded-full border transition ${checked ? 'border-accent bg-accent' : 'border-border-strong bg-surface-2'}`}
  >
    <span
      className={`absolute top-0.5 rounded-full transition-all ${checked ? 'left-[22px] bg-accent-contrast' : 'left-0.5 bg-text-muted'}`}
      style={{ height: 18, width: 18 }}
    />
  </button>
);

export const inputCls =
  'w-full rounded-2xl border border-border bg-bg px-4 py-2.5 text-sm text-text placeholder:text-text-muted focus:border-accent focus:outline-none';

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
    className={`rounded-2xl border px-4 py-2.5 text-sm ${tone === 'error' ? 'border-danger/40 text-danger' : 'border-accent/40 text-accent'}`}
  >
    {children}
  </p>
);

/** Page heading used at the top of every tab, matching the landing page's section headers. */
export const PageHead: React.FC<{ eyebrow: string; plain: string; italic: string; sub: string }> = ({
  eyebrow,
  plain,
  italic,
  sub,
}) => (
  <div className="mb-8 sm:mb-10">
    <Eyebrow label={eyebrow} className="mb-3" />
    <h1 className="font-display text-3xl font-bold tracking-tight text-text sm:text-4xl md:text-5xl">
      {plain}
      <SerifItalic>{italic}</SerifItalic>
    </h1>
    <p className="mt-3 max-w-xl text-sm leading-relaxed text-text-muted sm:text-base">{sub}</p>
  </div>
);
