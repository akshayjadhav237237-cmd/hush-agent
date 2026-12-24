import React from 'react';
import { ArrowRight } from 'lucide-react';

interface PillButtonProps {
  href?: string;
  onClick?: () => void;
  children: React.ReactNode;
  className?: string;
  target?: string;
  rel?: string;
  /** Only for the button form (no href). Use "submit" inside a form. */
  type?: 'button' | 'submit';
  disabled?: boolean;
}

export const PillButton: React.FC<PillButtonProps> = ({
  href,
  onClick,
  children,
  className = '',
  target,
  rel,
  type = 'button',
  disabled = false,
}) => {
  const content = (
    <>
      <span className="font-medium tracking-tight text-sm sm:text-[15px] text-[var(--v2-accent-ink)]">
        {children}
      </span>
      <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--v2-accent-ink)]/15 text-[var(--v2-accent-ink)] transition-transform duration-200 group-hover:translate-x-0.5">
        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
      </span>
    </>
  );

  const baseClasses = `group inline-flex min-h-11 items-center gap-3 rounded-full bg-[var(--v2-accent)] pl-5 pr-2 py-2 text-[var(--v2-accent-ink)] transition-opacity duration-200 hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--v2-accent)] cursor-pointer ${className}`;

  if (href) {
    return (
      <a href={href} className={baseClasses} target={target} rel={rel}>
        {content}
      </a>
    );
  }

  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`${baseClasses} disabled:cursor-not-allowed disabled:opacity-55`}
    >
      {content}
    </button>
  );
};
