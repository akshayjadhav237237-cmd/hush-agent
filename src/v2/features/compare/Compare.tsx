import React from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { SerifItalic } from '@/v2/ui/SerifItalic';
import { COPY_V2 } from '@/v2/data/copy.v2';
import { FileCode2 } from 'lucide-react';

export const Compare: React.FC = () => {
  return (
    <div className="w-full border-b border-[var(--v2-line)] py-20 sm:py-28">
      <Container>
        <div className="mb-12 sm:mb-14 grid grid-cols-1 lg:grid-cols-12 gap-6 items-end">
          <div className="lg:col-span-7">
            <Eyebrow label={COPY_V2.compare.eyebrow} className="mb-4" />
            <h2 className="font-display text-4xl sm:text-5xl font-normal leading-[1.05] text-[var(--v2-headline)]">
              {COPY_V2.compare.title.plain}
              <SerifItalic>{COPY_V2.compare.title.italic}</SerifItalic>
            </h2>
          </div>
          <p className="lg:col-span-5 font-body text-base leading-relaxed text-[var(--v2-muted)] lg:justify-self-end">
            {COPY_V2.compare.paragraph}
          </p>
        </div>

        <div className="overflow-hidden rounded-[var(--v2-radius-card)] border border-[var(--v2-line)] bg-[var(--v2-card)]">
          <div className="flex items-center justify-between border-b border-[var(--v2-line)] bg-[var(--v2-card-2)] px-5 py-3.5">
            <span className="inline-flex items-center gap-2 font-mono text-xs sm:text-sm text-[var(--v2-headline)]">
              <FileCode2 className="h-4 w-4 text-[var(--v2-accent)] shrink-0" aria-hidden="true" />
              <span>{COPY_V2.compare.fileHeader}</span>
            </span>
            <span className="hidden sm:inline font-mono text-[10px] uppercase tracking-[0.16em] text-[var(--v2-muted)]">
              Unified diff
            </span>
          </div>

          <div className="divide-y divide-[var(--v2-line)]">
            {COPY_V2.compare.groups.map((group) => (
              <div key={group.label} className="p-5 sm:p-6">
                <p className="mb-3 font-mono text-[11px] uppercase tracking-[0.14em] text-[var(--v2-muted)]">
                  {group.label}
                </p>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-sm">
                  <div className="flex items-start gap-3 rounded-lg border border-[var(--v2-diff-del)]/25 bg-[var(--v2-diff-del-bg)] p-4">
                    <span
                      aria-label="Manual workflow"
                      className="shrink-0 rounded px-1.5 py-0.5 font-mono text-[11px] font-medium text-[var(--v2-diff-del)]"
                    >
                      - MANUAL
                    </span>
                    <span className="font-body leading-relaxed text-[var(--v2-text)]/85">
                      {group.del}
                    </span>
                  </div>

                  <div className="flex items-start gap-3 rounded-lg border border-[var(--v2-diff-add)]/25 bg-[var(--v2-diff-add-bg)] p-4">
                    <span
                      aria-label="Hush workflow"
                      className="shrink-0 rounded px-1.5 py-0.5 font-mono text-[11px] font-medium text-[var(--v2-diff-add)]"
                    >
                      + HUSH
                    </span>
                    <span className="font-body leading-relaxed text-[var(--v2-headline)]">
                      {group.add}
                    </span>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>
      </Container>
    </div>
  );
};
