import React from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { SerifItalic } from '@/v2/ui/SerifItalic';
import { COPY_V2 } from '@/v2/data/copy.v2';
import { statusItems } from '@/v2/data/adapters';

/** Where Hush stands: tested, checked on real hardware, and not yet checked. Numbers come from generated data files. */
export const Stats: React.FC = () => {
  const c = COPY_V2.status;
  const items = statusItems();

  return (
    <div className="w-full py-16 sm:py-24 border-y border-[var(--v2-line)] bg-[var(--v2-card)]/30">
      <Container>
        <div className="max-w-3xl mb-10 sm:mb-14">
          <Eyebrow label={c.eyebrow} className="mb-4" />
          <h2 className="font-display font-medium text-3xl sm:text-4xl md:text-5xl text-[var(--v2-headline)] tracking-tight mb-4">
            {c.title.plain}
            <SerifItalic>{c.title.italic}</SerifItalic>
          </h2>
          <p className="font-body font-light text-base sm:text-lg text-[var(--v2-muted)] leading-relaxed">{c.paragraph}</p>
        </div>
        <dl className="grid grid-cols-1 md:grid-cols-3 gap-8 md:gap-0 md:divide-x divide-[var(--v2-line)]">
          {items.map((item) => (
            <div key={item.id} className="md:px-8 first:md:pl-0 last:md:pr-0">
              <dt className="flex items-center gap-2 font-mono text-xs uppercase tracking-[0.18em] text-[var(--v2-muted)] mb-3">
                <span
                  className={`h-2 w-2 shrink-0 rounded-full ${item.tone === 'good' ? 'bg-[var(--v2-accent)]' : 'bg-[var(--v2-warning)]'}`}
                  aria-hidden="true"
                />
                {item.label}
              </dt>
              <dd>
                <span className="block font-display font-semibold text-4xl sm:text-5xl text-[var(--v2-headline)] tracking-tight mb-3">
                  {item.value}
                </span>
                <span className="block font-body font-light text-sm text-[var(--v2-muted)] leading-relaxed">{item.detail}</span>
              </dd>
            </div>
          ))}
        </dl>
        <p className="mt-10 text-sm text-[var(--v2-muted)] font-body">
          <a
            href={c.limitationsHref}
            className="underline underline-offset-4 hover:text-[var(--v2-text)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)]"
          >
            Read the known limitations
          </a>{' '}
          before you rely on Hush for anything important.
        </p>
      </Container>
    </div>
  );
};
