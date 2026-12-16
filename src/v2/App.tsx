import React, { Suspense, lazy, useEffect, useRef, useState } from 'react';
import { Hero } from '@/v2/features/hero/Hero';
import { Manifesto } from '@/v2/features/manifesto/Manifesto';
import { Section } from '@/v2/ui/Section';
import { useIsClient } from '@/v2/ui/useIsClient';

// Everything below the first screens loads as separate chunks, so the first paint does not wait for it.
const Bento = lazy(() => import('@/v2/features/bento/Bento').then((m) => ({ default: m.Bento })));
const How = lazy(() => import('@/v2/features/how/How').then((m) => ({ default: m.How })));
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
 *
 * On the server and during hydration only the placeholder is rendered (no Suspense boundary, which would have to be
 * hydrated and loaded first). Afterwards, each below-the-fold chunk waits until it nears the viewport (or is linked
 * via URL hash) before fetching and mounting, keeping initial hydration and TBT off the critical path.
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

    const matchesHash = () =>
      Boolean(sectionId && window.location.hash === `#${sectionId}`);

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
  return (
    <div className="v2 min-h-screen bg-black v2-text-primary antialiased selection:bg-[var(--v2-accent)]/20 selection:text-[var(--v2-headline)] relative">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:px-4 focus:py-2 focus:bg-[#141414] focus:text-[#2EF27A] focus:border focus:border-[#2EF27A] focus:rounded-md focus:shadow-lg focus:outline-none focus:ring-2 focus:ring-[#2EF27A]"
      >
        Skip to content
      </a>

      <main id="main-content" tabIndex={-1} className="outline-none">
        {/* 1. Hero */}
        <Hero />

        {/* 2. Manifesto */}
        <Section id="manifesto">
          <Manifesto />
        </Section>

        {/* 3. Bento */}
        <Section id="bento">
          <Reserve sectionId="bento">
            <Bento />
          </Reserve>
        </Section>

        {/* 4. How */}
        <Section id="how">
          <Reserve sectionId="how">
            <How />
          </Reserve>
        </Section>

        {/* 5. Gates */}
        <Section id="gates">
          <Reserve sectionId="gates">
            <Gates />
          </Reserve>
        </Section>

        {/* 6. Compare */}
        <Section id="compare">
          <Reserve sectionId="compare">
            <Compare />
          </Reserve>
        </Section>

        {/* 7. Stats */}
        <Section id="stats">
          <Reserve sectionId="stats">
            <Stats />
          </Reserve>
        </Section>

        {/* 8. FAQ */}
        <Section id="faq">
          <Reserve sectionId="faq">
            <Faq />
          </Reserve>
        </Section>

        {/* 9. Plans and early access */}
        <Section id="plans">
          <Reserve sectionId="plans">
            <Pricing />
          </Reserve>
        </Section>

        {/* 10. Control panel */}
        <Section id="control-panel">
          <Reserve min="min-h-[20vh]" sectionId="control-panel">
            <ControlPanelCta />
          </Reserve>
        </Section>
      </main>

      {/* 11. Footer */}
      <Reserve min="min-h-[30vh]">
        <Footer />
      </Reserve>
    </div>
  );
};

export default App;
