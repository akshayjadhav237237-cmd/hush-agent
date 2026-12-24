import React from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { SerifItalic } from '@/v2/ui/SerifItalic';
import { PillButton } from '@/v2/ui/PillButton';
import { COPY_V2 } from '@/v2/data/copy.v2';

export const ControlPanelCta: React.FC = () => {
  const c = COPY_V2.controlPanel;
  return (
    <div className="w-full py-20 sm:py-28">
      <Container>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-center rounded-[var(--v2-radius-card)] border border-[var(--v2-line)] bg-[var(--v2-card)] p-8 sm:p-12 lg:p-14">
          <div className="lg:col-span-8">
            <Eyebrow label={c.eyebrow} className="mb-4" />
            <h2 className="font-display text-4xl sm:text-5xl font-normal leading-[1.05] text-[var(--v2-headline)]">
              {c.title.plain}
              <SerifItalic>{c.title.italic}</SerifItalic>
            </h2>
            <p className="mt-4 max-w-2xl font-body text-sm sm:text-base leading-relaxed text-[var(--v2-muted)]">
              {c.paragraph}
            </p>
          </div>
          <div className="lg:col-span-4 lg:flex lg:justify-end">
            <PillButton href={c.href}>{c.cta}</PillButton>
          </div>
        </div>
      </Container>
    </div>
  );
};
