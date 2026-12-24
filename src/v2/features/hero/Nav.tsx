import React, { useState, useEffect, useRef } from 'react';
import { COPY_V2 } from '@/v2/data/copy.v2';
import { Menu, X, ArrowUpRight } from 'lucide-react';
import { ThemeToggle, type Theme } from '@/v2/ui/ThemeToggle';

interface NavProps {
  theme: Theme;
  onToggleTheme: () => void;
}

export const Nav: React.FC<NavProps> = ({ theme, onToggleTheme }) => {
  const [activeSection, setActiveSection] = useState<string>('');
  const [mobileMenuOpen, setMobileMenuOpen] = useState<boolean>(false);

  const dialogRef = useRef<HTMLDivElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const triggerButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    const sectionIds = ['how', 'gates', 'status', 'faq'];
    const visibilityMap: Record<string, number> = {};

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          visibilityMap[entry.target.id] = entry.isIntersecting ? entry.intersectionRatio : 0;
        });

        if (window.scrollY < 260) {
          setActiveSection('');
          return;
        }

        let bestId = '';
        let maxRatio = 0;
        for (const [id, ratio] of Object.entries(visibilityMap)) {
          if (ratio > maxRatio) {
            maxRatio = ratio;
            bestId = id;
          }
        }

        if (bestId && maxRatio > 0) {
          setActiveSection(bestId);
        }
      },
      {
        rootMargin: '-15% 0px -45% 0px',
        threshold: [0, 0.1, 0.25, 0.5, 0.75, 1.0],
      }
    );

    sectionIds.forEach((id) => {
      const el = document.getElementById(id);
      if (el) observer.observe(el);
    });

    const handleScroll = () => {
      if (window.scrollY < 260) setActiveSection('');
    };
    window.addEventListener('scroll', handleScroll, { passive: true });

    return () => {
      observer.disconnect();
      window.removeEventListener('scroll', handleScroll);
    };
  }, []);

  useEffect(() => {
    const handleResize = () => {
      if (window.innerWidth >= 768) {
        setMobileMenuOpen(false);
      }
    };
    window.addEventListener('resize', handleResize);
    return () => window.removeEventListener('resize', handleResize);
  }, []);

  useEffect(() => {
    if (!mobileMenuOpen) return;

    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';

    const focusTimer = setTimeout(() => {
      closeButtonRef.current?.focus();
    }, 50);

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setMobileMenuOpen(false);
        triggerButtonRef.current?.focus();
      }

      if (e.key === 'Tab' && dialogRef.current) {
        const focusable = dialogRef.current.querySelectorAll<HTMLElement>(
          'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
        );
        if (focusable.length === 0) return;

        const firstEl = focusable[0];
        const lastEl = focusable[focusable.length - 1];

        if (e.shiftKey && document.activeElement === firstEl) {
          e.preventDefault();
          lastEl.focus();
        } else if (!e.shiftKey && document.activeElement === lastEl) {
          e.preventDefault();
          firstEl.focus();
        }
      }
    };

    window.addEventListener('keydown', handleKeyDown);

    return () => {
      clearTimeout(focusTimer);
      document.body.style.overflow = originalOverflow;
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [mobileMenuOpen]);

  const handleCloseMenu = () => {
    setMobileMenuOpen(false);
    triggerButtonRef.current?.focus();
  };

  return (
    <>
      <header className="sticky top-0 z-40 w-full border-b border-[var(--v2-line)] bg-[var(--v2-bg)]/95">
        <div className="mx-auto flex h-16 max-w-[1280px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
          {/* Brand */}
          <a
            href="#hero"
            aria-label="Hush home"
            className="inline-flex min-h-11 items-center gap-2.5 text-[var(--v2-headline)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] rounded-sm"
          >
            <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true" className="shrink-0">
              <rect x="0.75" y="0.75" width="18.5" height="18.5" rx="4.25" stroke="currentColor" strokeOpacity="0.28" strokeWidth="1.5" />
              <circle cx="10" cy="10" r="3.2" fill="var(--v2-accent)" />
            </svg>
            <span className="font-mono text-sm font-medium uppercase tracking-[0.14em]">
              Hush
            </span>
          </a>

          {/* Desktop Navigation */}
          <nav aria-label="Main Navigation" className="hidden md:flex items-center gap-6 lg:gap-7">
            {COPY_V2.nav.map((item) => {
              const isAnchor = item.href.startsWith('#');
              const targetId = isAnchor ? item.href.slice(1) : '';
              const isActive = isAnchor && activeSection === targetId;

              return (
                <a
                  key={item.label}
                  href={item.href}
                  aria-current={isActive ? 'true' : undefined}
                  target={item.external ? '_blank' : undefined}
                  rel={item.external ? 'noopener noreferrer' : undefined}
                  className={`relative inline-flex items-center gap-1 whitespace-nowrap font-body text-[13px] transition-colors focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] rounded-xs ${
                    isActive
                      ? 'font-medium text-[var(--v2-headline)]'
                      : 'text-[var(--v2-muted)] hover:text-[var(--v2-headline)]'
                  }`}
                >
                  <span>{item.label}</span>
                  {item.external && (
                    <ArrowUpRight className="h-3.5 w-3.5 opacity-60" aria-hidden="true" />
                  )}
                  {isActive && (
                    <span
                      className="absolute -bottom-[22px] left-0 right-0 h-[1.5px] bg-[var(--v2-accent)]"
                      aria-hidden="true"
                    />
                  )}
                </a>
              );
            })}
          </nav>

          {/* Right Controls */}
          <div className="flex items-center gap-2">
            <ThemeToggle theme={theme} onToggle={onToggleTheme} showLabel />

            <button
              type="button"
              ref={triggerButtonRef}
              onClick={() => setMobileMenuOpen(true)}
              aria-expanded={mobileMenuOpen}
              aria-controls="mobile-nav-dialog"
              aria-haspopup="dialog"
              aria-label="Open navigation menu"
              className="md:hidden inline-flex min-h-11 min-w-11 items-center justify-center rounded-full border border-[var(--v2-line)] text-[var(--v2-headline)] transition-colors hover:border-[var(--v2-line-strong)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] cursor-pointer"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>
          </div>
        </div>
      </header>

      {/* Accessible Mobile Menu Drawer */}
      {mobileMenuOpen && (
        <div
          ref={dialogRef}
          role="dialog"
          aria-modal="true"
          aria-label="Site Navigation"
          id="mobile-nav-dialog"
          className="fixed inset-0 z-50 md:hidden flex flex-col justify-between bg-[var(--v2-bg)] p-6"
        >
          <div className="flex items-center justify-between border-b border-[var(--v2-line)] pb-4">
            <div className="flex items-center gap-2 font-mono text-sm font-medium uppercase tracking-[0.14em] text-[var(--v2-headline)]">
              <span className="h-2 w-2 rounded-full bg-[var(--v2-accent)]" aria-hidden="true" />
              Hush
            </div>
            <div className="flex items-center gap-2">
              <ThemeToggle theme={theme} onToggle={onToggleTheme} />
              <button
                type="button"
                ref={closeButtonRef}
                onClick={handleCloseMenu}
                aria-label="Close navigation menu"
                className="inline-flex min-h-11 min-w-11 items-center justify-center rounded-full border border-[var(--v2-line)] text-[var(--v2-headline)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] cursor-pointer"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>
          </div>

          <nav aria-label="Mobile Navigation Links" className="flex flex-col divide-y divide-[var(--v2-line)] py-6">
            {COPY_V2.nav.map((item, idx) => {
              const isAnchor = item.href.startsWith('#');
              const targetId = isAnchor ? item.href.slice(1) : '';
              const isActive = isAnchor && activeSection === targetId;

              return (
                <a
                  key={item.label}
                  href={item.href}
                  onClick={handleCloseMenu}
                  aria-current={isActive ? 'true' : undefined}
                  target={item.external ? '_blank' : undefined}
                  rel={item.external ? 'noopener noreferrer' : undefined}
                  className={`flex items-center justify-between py-4 text-xl transition-colors ${
                    isActive
                      ? 'font-medium text-[var(--v2-headline)]'
                      : 'text-[var(--v2-muted)] hover:text-[var(--v2-headline)]'
                  }`}
                >
                  <span className="flex items-center gap-3">
                    {isActive && (
                      <span className="h-1.5 w-1.5 rounded-full bg-[var(--v2-accent)]" aria-hidden="true" />
                    )}
                    {item.label}
                  </span>
                  {item.external ? (
                    <ArrowUpRight className="h-5 w-5 opacity-60" aria-hidden="true" />
                  ) : (
                    <span className="font-mono text-xs text-[var(--v2-muted)]">0{idx + 1}</span>
                  )}
                </a>
              );
            })}
          </nav>

          <div className="border-t border-[var(--v2-line)] pt-4 font-mono text-xs text-[var(--v2-muted)]">
            {COPY_V2.hero.tagline}
          </div>
        </div>
      )}
    </>
  );
};
