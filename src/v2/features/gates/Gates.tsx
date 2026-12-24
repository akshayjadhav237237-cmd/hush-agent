import React from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { SerifItalic } from '@/v2/ui/SerifItalic';
import { COPY_V2 } from '@/v2/data/copy.v2';
import { gatesList } from '@/v2/data/adapters';

export const Gates: React.FC = () => {
  const gates = gatesList();

  return (
    <div className="w-full border-b border-[var(--v2-line)] py-20 sm:py-28">
      <Container>
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-12 items-start">
          {/* Left sticky explanation + inline SVG enforcement schematic */}
          <div className="lg:col-span-4 lg:sticky lg:top-24">
            <Eyebrow label={COPY_V2.gates.eyebrow} className="mb-4" />
            <h2 className="font-display text-4xl sm:text-5xl font-normal leading-[1.05] text-[var(--v2-headline)]">
              {COPY_V2.gates.title.plain}
              <SerifItalic>{COPY_V2.gates.title.italic}</SerifItalic>
              {COPY_V2.gates.title.after}
            </h2>
            <p className="mt-5 font-body text-sm sm:text-base leading-relaxed text-[var(--v2-muted)]">
              {COPY_V2.gates.paragraph}
            </p>

            {/* Legend */}
            <div className="mt-8 space-y-3 border-t border-[var(--v2-line)] pt-6 font-body text-xs">
              <div className="flex items-start gap-3">
                <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-[var(--v2-accent)]" aria-hidden="true" />
                <div>
                  <p className="font-mono uppercase tracking-[0.12em] text-[var(--v2-headline)]">Enforced in code</p>
                  <p className="mt-0.5 text-[var(--v2-muted)]">Deterministic checks that halt execution regardless of model output.</p>
                </div>
              </div>
              <div className="flex items-start gap-3">
                <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-[var(--v2-warning)]" aria-hidden="true" />
                <div>
                  <p className="font-mono uppercase tracking-[0.12em] text-[var(--v2-warning)]">Judged by the model</p>
                  <p className="mt-0.5 text-[var(--v2-muted)]">Heuristic checks that rely on screenshot reading and can miss edge cases.</p>
                </div>
              </div>
            </div>

            {/* Minimal inline SVG gate schematic */}
            <div className="mt-6 rounded-[var(--v2-radius-card)] border border-[var(--v2-line)] bg-[var(--v2-card)] p-4">
              <svg
                viewBox="0 0 280 56"
                className="block h-auto w-full"
                role="img"
                aria-label="Action passes through gate check; if clear it continues, if blocked it pauses for human reply"
              >
                <line x1="8" y1="28" x2="92" y2="28" stroke="var(--v2-line-strong)" strokeWidth="1.5" />
                <polygon points="92,24 100,28 92,32" fill="var(--v2-accent)" />

                <rect x="100" y="10" width="76" height="36" rx="8" fill="var(--v2-bg)" stroke="var(--v2-accent)" strokeWidth="1.25" />
                <text x="138" y="32" textAnchor="middle" fill="var(--v2-headline)" fontSize="10" fontFamily="var(--v2-font-mono)">
                  GATE
                </text>

                <line x1="176" y1="20" x2="220" y2="20" stroke="var(--v2-accent)" strokeWidth="1.25" />
                <text x="226" y="23" fill="var(--v2-accent)" fontSize="9" fontFamily="var(--v2-font-mono)">
                  CONTINUE
                </text>

                <line x1="176" y1="36" x2="220" y2="36" stroke="var(--v2-warning)" strokeWidth="1.25" />
                <text x="226" y="39" fill="var(--v2-warning)" fontSize="9" fontFamily="var(--v2-font-mono)">
                  ASK ONCE
                </text>

                <text x="8" y="19" fill="var(--v2-muted)" fontSize="8" fontFamily="var(--v2-font-mono)">
                  NEXT STEP
                </text>
              </svg>
            </div>
          </div>

          {/* Right editorial ledger of the 6 policy gates */}
          <ol className="lg:col-span-8 divide-y divide-[var(--v2-line)] border-y border-[var(--v2-line)]">
            {gates.map((gate, index) => {
              const indexStr = String(index + 1).padStart(2, '0');
              const isCode = gate.enforcement === 'code';

              return (
                <li key={gate.id} className="py-7 sm:py-8">
                  <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-baseline gap-3">
                      <span className="font-mono text-xs text-[var(--v2-muted)]">{indexStr}</span>
                      <h3 className="font-display text-2xl sm:text-[1.75rem] font-normal text-[var(--v2-headline)] leading-tight">
                        {gate.title}
                      </h3>
                    </div>

                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-mono text-[10px] uppercase tracking-[0.12em] ${
                        isCode
                          ? 'border-[var(--v2-accent)]/35 bg-[var(--v2-accent-soft)] text-[var(--v2-accent)]'
                          : 'border-[var(--v2-warning)]/35 bg-[var(--v2-warning-soft)] text-[var(--v2-warning)]'
                      }`}
                    >
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${isCode ? 'bg-[var(--v2-accent)]' : 'bg-[var(--v2-warning)]'}`}
                        aria-hidden="true"
                      />
                      <span>{isCode ? 'Enforced in code' : 'Judged by the model'}</span>
                    </span>
                  </div>

                  <p className="pl-7 font-body text-sm sm:text-[15px] leading-relaxed text-[var(--v2-muted)]">
                    {gate.detects}
                  </p>

                  <p className="mt-3 pl-7 font-body text-sm leading-relaxed text-[var(--v2-text)]">
                    <span className="font-mono text-[11px] uppercase tracking-[0.1em] text-[var(--v2-muted)] mr-2">
                      What happens:
                    </span>
                    {gate.action}
                  </p>
                </li>
              );
            })}
          </ol>
        </div>
      </Container>
    </div>
  );
};
