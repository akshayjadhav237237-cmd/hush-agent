import React from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { SerifItalic } from '@/v2/ui/SerifItalic';
import { COPY_V2 } from '@/v2/data/copy.v2';
import { statusItems } from '@/v2/data/adapters';
import { ArrowUpRight } from 'lucide-react';

/** Where Hush stands: automated tests vs real hardware verification. Numbers come from generated data files. */
export const Stats: React.FC = () => {
  const c = COPY_V2.status;
  const items = statusItems();

  return (
    <div className="w-full border-b border-[var(--v2-line)] bg-[var(--v2-card-2)]/35 py-20 sm:py-28">
      <Container>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 items-start">
          {/* Left column */}
          <div className="lg:col-span-5">
            <Eyebrow label={c.eyebrow} className="mb-4" />
            <h2 className="font-display text-4xl sm:text-5xl font-normal leading-[1.05] text-[var(--v2-headline)]">
              {c.title.plain}
              <SerifItalic>{c.title.italic}</SerifItalic>
            </h2>
            <p className="mt-5 font-body text-base leading-relaxed text-[var(--v2-muted)]">
              {c.paragraph}
            </p>
            <a
              href={c.limitationsHref}
              className="mt-7 inline-flex items-center gap-1.5 font-body text-sm font-medium text-[var(--v2-headline)] underline decoration-[var(--v2-line-strong)] underline-offset-4 transition-colors hover:decoration-[var(--v2-accent)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] rounded-xs"
            >
              <span>Read the known limitations</span>
              <ArrowUpRight className="h-4 w-4 opacity-70" aria-hidden="true" />
            </a>
          </div>

          {/* Right ledger */}
          <dl className="lg:col-span-7 divide-y divide-[var(--v2-line)] border-y border-[var(--v2-line)]">
            {items.map((item) => {
              const isGood = item.tone === 'good';
              return (
                <div
                  key={item.id}
                  className="grid grid-cols-1 sm:grid-cols-12 gap-3 sm:gap-6 py-7 items-baseline"
                >
                  <dt className="sm:col-span-5 flex items-center gap-2.5 font-mono text-[11px] uppercase tracking-[0.14em] text-[var(--v2-muted)]">
                    <span
                      className={`h-2 w-2 shrink-0 rounded-full ${isGood ? 'bg-[var(--v2-accent)]' : 'bg-[var(--v2-warning)]'}`}
                      aria-hidden="true"
                    />
                    <span>{item.label}</span>
                  </dt>
                  <dd className="sm:col-span-7">
                    <span className="block font-display text-4xl sm:text-5xl font-normal leading-none text-[var(--v2-headline)]">
                      {item.value}
                    </span>
                    <span className="mt-2.5 block font-body text-sm leading-relaxed text-[var(--v2-muted)]">
                      {item.detail}
                    </span>
                  </dd>
                </div>
              );
            })}
          </dl>
        </div>
      </Container>
    </div>
  );
};
