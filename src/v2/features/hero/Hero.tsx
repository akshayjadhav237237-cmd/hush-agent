import React from 'react';
import { VideoBg } from '@/v2/ui/VideoBg';
import { HERO_MEDIA } from '@/v2/data/media';
import { COPY_V2 } from '@/v2/data/copy.v2';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { PillButton } from '@/v2/ui/PillButton';
import { ArrowUpRight } from 'lucide-react';
import { Container } from '@/v2/ui/Container';

export const Hero: React.FC = () => {
  return (
    <section
      id="hero"
      aria-label="Hero"
      className="relative w-full border-b border-[var(--v2-line)] bg-[var(--v2-bg)]"
    >
      <Container className="py-14 sm:py-20 lg:py-24">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-10 lg:gap-12 items-end">
          {/* Left Dominant Editorial Column */}
          <div className="lg:col-span-7 flex flex-col items-start">
            <Eyebrow label={COPY_V2.hero.eyebrow} className="mb-6" />

            <h1 className="font-display font-normal text-[clamp(4.25rem,11vw,8.5rem)] leading-[0.88] tracking-[-0.03em] text-[var(--v2-headline)]">
              {COPY_V2.hero.wordmark}
              <span className="text-[var(--v2-accent)]" aria-hidden="true">.</span>
            </h1>

            <p className="mt-5 font-display italic text-2xl sm:text-3xl lg:text-[2.25rem] leading-[1.12] text-[var(--v2-headline)]">
              {COPY_V2.hero.tagline}
            </p>

            <p className="mt-6 max-w-xl font-body text-base sm:text-[17px] leading-relaxed text-[var(--v2-muted)]">
              {COPY_V2.hero.paragraph}
            </p>

            <p className="mt-4 font-mono text-xs text-[var(--v2-text)]/80">
              {COPY_V2.hero.costNote}
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-5">
              <PillButton href={COPY_V2.hero.ctaPillHref}>
                {COPY_V2.hero.ctaPill}
              </PillButton>

              <a
                href={COPY_V2.hero.textLinkHref}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex min-h-11 items-center gap-1.5 font-body text-sm text-[var(--v2-text)] underline decoration-[var(--v2-line-strong)] underline-offset-4 transition-colors hover:decoration-[var(--v2-accent)] hover:text-[var(--v2-headline)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] rounded-xs"
              >
                <span>{COPY_V2.hero.textLink}</span>
                <ArrowUpRight className="h-4 w-4 opacity-70" aria-hidden="true" />
              </a>
            </div>
          </div>

          {/* Right Framed Run Visual + Inline SVG Signal Trace */}
          <div className="lg:col-span-5 flex flex-col gap-4">
            <figure className="overflow-hidden rounded-[var(--v2-radius-card)] border border-[var(--v2-line)] bg-[var(--v2-card)]">
              <div className="flex items-center justify-between border-b border-[var(--v2-line)] px-4 py-2.5 font-mono text-[10px] uppercase tracking-[0.14em] text-[var(--v2-muted)]">
                <span>hush-run-loop</span>
                <span className="inline-flex items-center gap-1.5">
                  <span className="h-1.5 w-1.5 rounded-full bg-[var(--v2-accent)] hush-signal-dot" aria-hidden="true" />
                  <span>Quiet</span>
                </span>
              </div>

              <div className="relative aspect-[16/10] w-full bg-[#0b0c0b]">
                <VideoBg
                  mp4Src={HERO_MEDIA.src}
                  webmSrc={HERO_MEDIA.webm}
                  posterSrc={HERO_MEDIA.poster}
                  alt="Preview of the Hush desktop orchestration loop"
                  className="absolute inset-0"
                />
              </div>

              <figcaption className="border-t border-[var(--v2-line)] px-4 py-3 font-body text-xs leading-relaxed text-[var(--v2-muted)]">
                {COPY_V2.hero.mediaCaption}
              </figcaption>
            </figure>

            {/* Crisp Inline SVG Signal Trace */}
            <div className="rounded-[var(--v2-radius-card)] border border-[var(--v2-line)] bg-[var(--v2-card)] px-4 py-3.5">
              <div className="mb-2 flex items-center justify-between font-mono text-[10px] uppercase tracking-[0.14em] text-[var(--v2-muted)]">
                <span>Signal behavior</span>
                <span className="text-[var(--v2-accent)]">Silent until gate trips</span>
              </div>
              <svg
                viewBox="0 0 360 44"
                className="block h-11 w-full"
                role="img"
                aria-label="Flat quiet signal while planning, researching, and building, rising once at a human gate"
              >
                {/* Baseline */}
                <line x1="0" y1="30" x2="360" y2="30" stroke="var(--v2-line)" strokeWidth="1" />
                {/* Quiet flatline to gate pulse */}
                <path
                  d="M0 30 L215 30 L226 30 L234 10 L242 36 L250 18 L258 30 L360 30"
                  fill="none"
                  stroke="var(--v2-accent)"
                  strokeWidth="1.75"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                />
                {/* Gate marker */}
                <circle cx="234" cy="10" r="3" fill="var(--v2-warning)" />
                {/* Labels */}
                <text x="4" y="42" fill="var(--v2-muted)" fontSize="8" fontFamily="var(--v2-font-mono)">
                  PLAN
                </text>
                <text x="72" y="42" fill="var(--v2-muted)" fontSize="8" fontFamily="var(--v2-font-mono)">
                  RESEARCH
                </text>
                <text x="155" y="42" fill="var(--v2-muted)" fontSize="8" fontFamily="var(--v2-font-mono)">
                  BUILD
                </text>
                <text x="223" y="42" fill="var(--v2-warning)" fontSize="8" fontFamily="var(--v2-font-mono)">
                  GATE
                </text>
                <text x="296" y="42" fill="var(--v2-muted)" fontSize="8" fontFamily="var(--v2-font-mono)">
                  RESUME
                </text>
              </svg>
            </div>
          </div>
        </div>
      </Container>
    </section>
  );
};
