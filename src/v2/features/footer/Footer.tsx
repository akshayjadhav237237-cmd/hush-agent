import React from 'react';
import { Container } from '@/v2/ui/Container';
import { COPY_V2 } from '@/v2/data/copy.v2';
import { HACKATHON_NAME, DEVPOST_URL } from '@/data/brand';
import { ArrowUpRight } from 'lucide-react';
import { ThemeToggle, type Theme } from '@/v2/ui/ThemeToggle';

interface FooterProps {
  theme?: Theme;
  onToggleTheme?: () => void;
}

export const Footer: React.FC<FooterProps> = ({ theme, onToggleTheme }) => {
  const hasBuiltFor =
    Boolean(HACKATHON_NAME) &&
    HACKATHON_NAME !== 'TODO' &&
    Boolean(DEVPOST_URL) &&
    DEVPOST_URL !== 'TODO';

  return (
    <footer id="footer" className="w-full border-t border-[var(--v2-line)] bg-[var(--v2-bg)] py-16 sm:py-20 text-xs">
      <Container>
        <div
          className={`grid grid-cols-1 ${
            hasBuiltFor ? 'md:grid-cols-5 lg:grid-cols-6' : 'md:grid-cols-4 lg:grid-cols-5'
          } gap-10 sm:gap-12 mb-14`}
        >
          {/* Brand Column */}
          <div className="lg:col-span-2">
            <div className="mb-3 flex items-center gap-2.5 text-[var(--v2-headline)]">
              <svg width="18" height="18" viewBox="0 0 20 20" fill="none" aria-hidden="true" className="shrink-0">
                <rect x="0.75" y="0.75" width="18.5" height="18.5" rx="4.25" stroke="currentColor" strokeOpacity="0.28" strokeWidth="1.5" />
                <circle cx="10" cy="10" r="3.2" fill="var(--v2-accent)" />
              </svg>
              <span className="font-mono text-sm font-medium uppercase tracking-[0.14em]">
                {COPY_V2.footer.wordmark}
              </span>
            </div>

            <p className="mb-3 max-w-sm font-body text-sm leading-relaxed text-[var(--v2-muted)]">
              {COPY_V2.footer.tagline}
            </p>
            <p className="mb-6 max-w-sm font-body text-sm leading-relaxed text-[var(--v2-muted)]">
              <a
                href={COPY_V2.footer.madeByHref}
                target="_blank"
                rel="noopener noreferrer author"
                className="underline decoration-[var(--v2-line-strong)] underline-offset-4 hover:text-[var(--v2-headline)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] rounded-xs"
              >
                {COPY_V2.footer.madeBy}
              </a>
            </p>

            {theme && onToggleTheme && (
              <ThemeToggle theme={theme} onToggle={onToggleTheme} showLabel />
            )}
          </div>

          {/* Quick Links */}
          <div>
            <h3 className="mb-4 font-mono text-[10px] uppercase tracking-[0.16em] text-[var(--v2-muted)]">
              Quick links
            </h3>
            <ul className="space-y-0 md:space-y-2.5 font-body text-sm">
              {COPY_V2.footer.quickLinks.map((link) => (
                <li key={link.label}>
                  <a
                    href={link.href}
                    className="inline-flex min-h-11 items-center md:min-h-0 text-[var(--v2-text)]/80 transition-colors hover:text-[var(--v2-accent)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] rounded-xs"
                  >
                    {link.label}
                  </a>
                </li>
              ))}
            </ul>
          </div>

          {/* Resources */}
          <div>
            <h3 className="mb-4 font-mono text-[10px] uppercase tracking-[0.16em] text-[var(--v2-muted)]">
              Resources
            </h3>
            <ul className="space-y-0 md:space-y-2.5 font-body text-sm">
              {COPY_V2.footer.resourceLinks.map((link) => (
                <li key={link.label}>
                  <a
                    href={link.href}
                    className="inline-flex min-h-11 items-center md:min-h-0 text-[var(--v2-text)]/80 transition-colors hover:text-[var(--v2-accent)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] rounded-xs"
                  >
                    {link.label}
                  </a>
                </li>
              ))}
            </ul>
          </div>

          {/* Project */}
          <div>
            <h3 className="mb-4 font-mono text-[10px] uppercase tracking-[0.16em] text-[var(--v2-muted)]">
              Project
            </h3>
            <ul className="space-y-0 md:space-y-2.5 font-body text-sm">
              {COPY_V2.footer.projectLinks.map((link) => (
                <li key={link.label}>
                  <a
                    href={link.href}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex min-h-11 items-center gap-1 md:min-h-0 text-[var(--v2-text)]/80 transition-colors hover:text-[var(--v2-accent)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] rounded-xs"
                  >
                    <span>{link.label}</span>
                    <ArrowUpRight className="h-3.5 w-3.5 opacity-60" aria-hidden="true" />
                  </a>
                </li>
              ))}
            </ul>
          </div>

          {hasBuiltFor && (
            <div>
              <h3 className="mb-4 font-mono text-[10px] uppercase tracking-[0.16em] text-[var(--v2-muted)]">
                Built for
              </h3>
              <ul className="space-y-2.5 font-body text-sm">
                <li>
                  <a
                    href={DEVPOST_URL}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-[var(--v2-text)]/80 transition-colors hover:text-[var(--v2-accent)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] rounded-xs"
                  >
                    <span>{HACKATHON_NAME}</span>
                    <ArrowUpRight className="h-3.5 w-3.5 opacity-60" aria-hidden="true" />
                  </a>
                </li>
              </ul>
            </div>
          )}
        </div>

        <div className="flex flex-col md:flex-row items-start md:items-center justify-between gap-4 border-t border-[var(--v2-line)] pt-8 font-mono text-[11px] leading-relaxed text-[var(--v2-muted)]">
          <p className="max-w-2xl">{COPY_V2.footer.attribution}</p>
          <p className="shrink-0">{COPY_V2.footer.license}</p>
        </div>
      </Container>
    </footer>
  );
};

export default Footer;
