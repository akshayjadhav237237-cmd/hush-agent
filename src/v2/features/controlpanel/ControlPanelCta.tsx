import React from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { SerifItalic } from '@/v2/ui/SerifItalic';
import { PillButton } from '@/v2/ui/PillButton';
import { COPY_V2 } from '@/v2/data/copy.v2';

export const ControlPanelCta: React.FC = () => {
  const c = COPY_V2.controlPanel;
  return (
    <div className="w-full py-16 sm:py-24">
      <Container size="narrow">
        <div className="rounded-[40px] border border-[var(--v2-line)] bg-[var(--v2-card)] px-6 py-14 text-center sm:px-12 sm:py-20">
          <div className="mb-4 flex justify-center">
            <Eyebrow label={c.eyebrow} />
          </div>
          <h2 className="font-display text-3xl font-bold tracking-tight text-[var(--v2-headline)] sm:text-4xl md:text-5xl">
            {c.title.plain}
            <SerifItalic>{c.title.italic}</SerifItalic>
          </h2>
          <p className="mx-auto mt-5 max-w-xl text-sm leading-relaxed text-[var(--v2-muted)] sm:text-base">{c.paragraph}</p>
          <div className="mt-8 flex justify-center">
            <PillButton href={c.href}>{c.cta}</PillButton>
          </div>
        </div>
      </Container>
    </div>
  );
};
