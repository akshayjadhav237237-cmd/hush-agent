import React, { useMemo } from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { WordReveal } from '@/v2/ui/reveal/WordReveal';
import { COPY_V2 } from '@/v2/data/copy.v2';

export const Manifesto: React.FC = () => {
  const headlineTokens = useMemo(() => {
    const { part1, italic, part2 } = COPY_V2.manifesto.headline;
    const tokens: Array<{ word: string; isItalic?: boolean }> = [];

    part1.trim().split(/\s+/).filter(Boolean).forEach((w) => tokens.push({ word: w }));
    italic.trim().split(/\s+/).filter(Boolean).forEach((w) => tokens.push({ word: w, isItalic: true }));
    part2.trim().split(/\s+/).filter(Boolean).forEach((w) => tokens.push({ word: w }));

    return tokens;
  }, []);

  return (
    <div className="w-full border-b border-[var(--v2-line)] py-20 sm:py-28">
      <Container>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-start">
          {/* Left quiet editorial column */}
          <div className="lg:col-span-4 flex flex-col gap-4 lg:pt-2">
            <Eyebrow label={COPY_V2.manifesto.eyebrow} />
            <p className="max-w-xs font-body text-sm leading-relaxed text-[var(--v2-muted)]">
              {COPY_V2.manifesto.aside}
            </p>
          </div>

          {/* Right dominant statement column */}
          <div className="lg:col-span-8">
            <WordReveal
              tokens={headlineTokens}
              className="font-display text-3xl sm:text-4xl lg:text-[3rem] leading-[1.12] font-normal tracking-[-0.015em] text-[var(--v2-headline)]"
            />

            <p className="mt-8 max-w-2xl font-body text-base sm:text-lg leading-relaxed text-[var(--v2-muted)]">
              {COPY_V2.manifesto.paragraph}
            </p>

            <div className="mt-10 grid grid-cols-1 sm:grid-cols-2 gap-4 border-t border-[var(--v2-line)] pt-6 font-mono text-xs text-[var(--v2-muted)]">
              <p>{COPY_V2.manifesto.lineA}</p>
              <p className="text-[var(--v2-accent)]">{COPY_V2.manifesto.lineB}</p>
            </div>
          </div>
        </div>
      </Container>
    </div>
  );
};
