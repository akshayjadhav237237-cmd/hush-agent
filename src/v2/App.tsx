import React, { Suspense, lazy, useEffect, useRef, useState } from 'react';
import { Nav } from '@/v2/features/hero/Nav';
import { Hero } from '@/v2/features/hero/Hero';
import { Manifesto } from '@/v2/features/manifesto/Manifesto';
import { Section } from '@/v2/ui/Section';
import { useIsClient } from '@/v2/ui/useIsClient';
import { useTheme } from '@/v2/ui/ThemeToggle';

// Everything below the first screens loads as separate chunks, so the first paint does not wait for it.
const Bento = lazy(() => import('@/v2/features/bento/Bento').then((m) => ({ default: m.Bento })));
const How = lazy(() => import('@/v2/features/how/How').then((m) => ({ default: m.How })));
const Watch = lazy(() => import('@/v2/features/watch/Watch').then((m) => ({ default: m.Watch })));
const Gates = lazy(() => import('@/v2/features/gates/Gates').then((m) => ({ default: m.Gates })));
const Compare = lazy(() => import('@/v2/features/compare/Compare').then((m) => ({ default: m.Compare })));
const Stats = lazy(() => import('@/v2/features/stats/Stats').then((m) => ({ default: m.Stats })));
const Faq = lazy(() => import('@/v2/features/faq/Faq').then((m) => ({ default: m.Faq })));
const Pricing = lazy(() => import('@/v2/features/pricing/Pricing').then((m) => ({ default: m.Pricing })));
const ControlPanelCta = lazy(() =>
  import('@/v2/features/controlpanel/ControlPanelCta').then((m) => ({ default: m.ControlPanelCta })),
);
const Footer = lazy(() => import('@/v2/features/footer/Footer').then((m) => ({ default: m.Footer })));

/**
 * Reserves some height for a section that loads as its own chunk, so the page does not jump around.
 */
const Reserve: React.FC<{ children: React.ReactNode; min?: string; sectionId?: string }> = ({
  children,
  min = 'min-h-[40vh]',
  sectionId,
}) => {
  const isClient = useIsClient();
  const placeholderRef = useRef<HTMLDivElement>(null);
  const [shouldLoad, setShouldLoad] = useState(false);

  useEffect(() => {
    if (!isClient || shouldLoad) return;

    const matchesHash = () => Boolean(sectionId && window.location.hash === `#${sectionId}`);

    if (matchesHash() || typeof IntersectionObserver === 'undefined') {
      setShouldLoad(true);
      return;
    }

    const onHashChange = () => {
      if (matchesHash()) setShouldLoad(true);
    };
    window.addEventListener('hashchange', onHashChange);

    const el = placeholderRef.current;
    if (!el) {
      return () => window.removeEventListener('hashchange', onHashChange);
    }

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setShouldLoad(true);
          observer.disconnect();
        }
      },
      { rootMargin: '400px 0px' },
    );
    observer.observe(el);

    return () => {
      observer.disconnect();
      window.removeEventListener('hashchange', onHashChange);
    };
  }, [isClient, shouldLoad, sectionId]);

  const placeholder = <div ref={placeholderRef} aria-hidden="true" className={min} />;
  return isClient && shouldLoad ? <Suspense fallback={placeholder}>{children}</Suspense> : placeholder;
};

export const App: React.FC = () => {
  const { theme, toggleTheme } = useTheme();

  return (
    <div
      data-theme={theme}
      className="v2 min-h-screen bg-[var(--v2-bg)] text-[var(--v2-text)] antialiased relative"
    >
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:rounded-md focus:border focus:border-[var(--v2-accent)] focus:bg-[var(--v2-card)] focus:px-4 focus:py-2 focus:text-[var(--v2-accent)] focus:shadow-lg focus:outline-none focus:ring-2 focus:ring-[var(--v2-accent)]"
      >
        Skip to content
      </a>

      <Nav theme={theme} onToggleTheme={toggleTheme} />

      <main id="main-content" tabIndex={-1} className="outline-none">
        {/* 1. Hero */}
        <Hero />

        {/* 2. Premise / Manifesto */}
        <Section id="manifesto">
          <Manifesto />
        </Section>

        {/* 3. Architecture Ledger & Loop Schematic */}
        <Section id="bento">
          <Reserve sectionId="bento">
            <Bento />
          </Reserve>
        </Section>

        {/* 4. How It Works */}
        <Section id="how">
          <Reserve sectionId="how">
            <How />
          </Reserve>
        </Section>

        {/* 5. While It Works */}
        <Section id="watch">
          <Reserve sectionId="watch">
            <Watch />
          </Reserve>
        </Section>

        {/* 6. Attention Gates */}
        <Section id="gates">
          <Reserve sectionId="gates">
            <Gates />
          </Reserve>
        </Section>

        {/* 7. Before and After */}
        <Section id="compare">
          <Reserve sectionId="compare">
            <Compare />
          </Reserve>
        </Section>

        {/* 8. Verification Status */}
        <Section id="status">
          <Reserve sectionId="status">
            <Stats />
          </Reserve>
        </Section>

        {/* 9. FAQ */}
        <Section id="faq">
          <Reserve sectionId="faq">
            <Faq />
          </Reserve>
        </Section>

        {/* 10. Plans and Costs */}
        <Section id="plans">
          <Reserve sectionId="plans">
            <Pricing />
          </Reserve>
        </Section>

        {/* 11. Control Panel */}
        <Section id="control-panel">
          <Reserve min="min-h-[20vh]" sectionId="control-panel">
            <ControlPanelCta />
          </Reserve>
        </Section>
      </main>

      {/* 12. Footer */}
      <Reserve min="min-h-[30vh]">
        <Footer theme={theme} onToggleTheme={toggleTheme} />
      </Reserve>
    </div>
  );
};

export default App;
