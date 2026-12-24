import React, { useEffect, useRef, useState } from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { SerifItalic } from '@/v2/ui/SerifItalic';
import { BENTO_MEDIA } from '@/v2/data/media';
import { COPY_V2 } from '@/v2/data/copy.v2';
import { bentoCards } from '@/v2/data/adapters';
import { ArrowUpRight } from 'lucide-react';
import { useReducedMotion } from '@/v2/ui/useReducedMotion';

export const Bento: React.FC = () => {
  const cards = bentoCards();
  const reducedMotion = useReducedMotion();
  const videoRef = useRef<HTMLVideoElement>(null);
  const sectionRef = useRef<HTMLDivElement>(null);
  const [isInView, setIsInView] = useState(false);

  useEffect(() => {
    const el = sectionRef.current;
    if (!el || typeof IntersectionObserver === 'undefined') {
      setIsInView(true);
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setIsInView(true);
          observer.disconnect();
        }
      },
      { threshold: 0.1 }
    );

    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (reducedMotion || !isInView) return;
    const video = videoRef.current;
    if (!video) return;

    video.defaultMuted = true;
    video.muted = true;
    const p = video.play();
    if (p !== undefined) p.catch(() => {});
  }, [reducedMotion, isInView]);

  return (
    <div ref={sectionRef} className="w-full border-b border-[var(--v2-line)] py-20 sm:py-28">
      <Container>
        {/* Header */}
        <div className="mb-12 sm:mb-16 max-w-2xl">
          <Eyebrow label={COPY_V2.bento.eyebrow} className="mb-4" />
          <h2 className="font-display text-4xl sm:text-5xl font-normal leading-[1.05] text-[var(--v2-headline)]">
            {COPY_V2.bento.title.plain}
            <SerifItalic>{COPY_V2.bento.title.italic}</SerifItalic>
          </h2>
          <p className="mt-4 font-body text-base text-[var(--v2-muted)] leading-relaxed">
            {COPY_V2.bento.subtitle}
          </p>
        </div>

        {/* Asymmetric editorial grid: 7-col visual + schematic, 5-col stacked ledger */}
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 lg:gap-12 items-start">
          {/* Left Dominant Column */}
          <div className="lg:col-span-7 flex flex-col gap-6">
            {/* Framed loop visual */}
            <figure className="overflow-hidden rounded-[var(--v2-radius-card)] border border-[var(--v2-line)] bg-[var(--v2-card)]">
              <div className="relative aspect-[16/9] w-full bg-[#0b0c0b]">
                {reducedMotion || !isInView ? (
                  <img
                    src={BENTO_MEDIA.poster}
                    alt={COPY_V2.bento.tile1.caption}
                    loading="lazy"
                    decoding="async"
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <video
                    ref={videoRef}
                    autoPlay
                    muted
                    loop
                    playsInline
                    controls={false}
                    poster={BENTO_MEDIA.poster}
                    className="h-full w-full object-cover"
                    aria-hidden="true"
                  >
                    {BENTO_MEDIA.webm && <source src={BENTO_MEDIA.webm} type="video/webm" />}
                    <source src={BENTO_MEDIA.src} type="video/mp4" />
                  </video>
                )}
              </div>
              <figcaption className="flex items-center justify-between gap-4 border-t border-[var(--v2-line)] px-5 py-3 font-mono text-[11px] text-[var(--v2-muted)]">
                <span>{COPY_V2.bento.tile1.caption}</span>
                <span className="shrink-0 text-[var(--v2-accent)]">Gemma 4</span>
              </figcaption>
            </figure>

            {/* Inline SVG Orchestration Loop Diagram */}
            <div className="rounded-[var(--v2-radius-card)] border border-[var(--v2-line)] bg-[var(--v2-card)] p-5 sm:p-6">
              <div className="mb-4 flex items-center justify-between font-mono text-[10px] uppercase tracking-[0.16em] text-[var(--v2-muted)]">
                <span>Loop schematic</span>
                <span>Graphify parses locally</span>
              </div>
              <svg
                viewBox="0 0 640 164"
                className="block h-auto w-full"
                role="img"
                aria-label="Orchestration diagram: Claude plans, Gemini Deep Research investigates, Antigravity builds, Graphify maps the code and feeds back to Claude, while attention gates pause for a human when needed"
              >
                {/* Connecting arrows top row */}
                <line x1="128" y1="48" x2="174" y2="48" stroke="var(--v2-line-strong)" strokeWidth="1.5" />
                <polygon points="174,44 182,48 174,52" fill="var(--v2-accent)" />

                <line x1="308" y1="48" x2="354" y2="48" stroke="var(--v2-line-strong)" strokeWidth="1.5" />
                <polygon points="354,44 362,48 354,52" fill="var(--v2-accent)" />

                <line x1="488" y1="48" x2="520" y2="48" stroke="var(--v2-line-strong)" strokeWidth="1.5" />
                <polygon points="520,44 528,48 520,52" fill="var(--v2-accent)" />

                {/* Return loop from Graphify to Claude */}
                <path
                  d="M582 76 L582 118 Q582 128 572 128 L76 128 Q66 128 66 118 L66 84"
                  fill="none"
                  stroke="var(--v2-accent)"
                  strokeWidth="1.25"
                  strokeDasharray="4 4"
                />
                <polygon points="62,84 66,76 70,84" fill="var(--v2-accent)" />

                {/* Branch to Human Gate */}
                <line x1="425" y1="76" x2="425" y2="108" stroke="var(--v2-warning)" strokeWidth="1.25" />
                <circle cx="425" cy="128" r="4" fill="var(--v2-warning)" />

                {/* Boxes */}
                <g>
                  <rect x="10" y="20" width="118" height="56" rx="10" fill="var(--v2-bg)" stroke="var(--v2-line-strong)" strokeWidth="1" />
                  <text x="69" y="44" textAnchor="middle" fill="var(--v2-headline)" fontSize="13" fontWeight="500" fontFamily="var(--v2-font-body)">
                    Claude
                  </text>
                  <text x="69" y="62" textAnchor="middle" fill="var(--v2-muted)" fontSize="10" fontFamily="var(--v2-font-mono)">
                    01 plan
                  </text>
                </g>

                <g>
                  <rect x="182" y="20" width="126" height="56" rx="10" fill="var(--v2-bg)" stroke="var(--v2-line-strong)" strokeWidth="1" />
                  <text x="245" y="44" textAnchor="middle" fill="var(--v2-headline)" fontSize="13" fontWeight="500" fontFamily="var(--v2-font-body)">
                    Gemini
                  </text>
                  <text x="245" y="62" textAnchor="middle" fill="var(--v2-muted)" fontSize="10" fontFamily="var(--v2-font-mono)">
                    02 research
                  </text>
                </g>

                <g>
                  <rect x="362" y="20" width="126" height="56" rx="10" fill="var(--v2-bg)" stroke="var(--v2-line-strong)" strokeWidth="1" />
                  <text x="425" y="44" textAnchor="middle" fill="var(--v2-headline)" fontSize="13" fontWeight="500" fontFamily="var(--v2-font-body)">
                    Antigravity
                  </text>
                  <text x="425" y="62" textAnchor="middle" fill="var(--v2-muted)" fontSize="10" fontFamily="var(--v2-font-mono)">
                    03 build
                  </text>
                </g>

                <g>
                  <rect x="528" y="20" width="102" height="56" rx="10" fill="var(--v2-bg)" stroke="var(--v2-accent)" strokeWidth="1.25" />
                  <text x="579" y="44" textAnchor="middle" fill="var(--v2-headline)" fontSize="13" fontWeight="500" fontFamily="var(--v2-font-body)">
                    Graphify
                  </text>
                  <text x="579" y="62" textAnchor="middle" fill="var(--v2-accent)" fontSize="10" fontFamily="var(--v2-font-mono)">
                    04 map
                  </text>
                </g>

                {/* Labels on return & gate */}
                <text x="240" y="148" textAnchor="middle" fill="var(--v2-muted)" fontSize="10" fontFamily="var(--v2-font-mono)">
                  real file paths + symbols fed back to Claude
                </text>
                <text x="425" y="148" textAnchor="middle" fill="var(--v2-warning)" fontSize="10" fontFamily="var(--v2-font-mono)">
                  gate trips → ask human
                </text>
              </svg>
            </div>
          </div>

          {/* Right Column: Editorial Numbered Ledger (not identical cards) */}
          <div className="lg:col-span-5 divide-y divide-[var(--v2-line)] border-y border-[var(--v2-line)]">
            {cards.map((card) => (
              <article key={card.number} className="py-7 first:pt-6 last:pb-6">
                <div className="mb-3 flex items-baseline justify-between gap-4">
                  <div className="flex items-baseline gap-3">
                    <span className="font-mono text-xs text-[var(--v2-accent)]">{card.number}</span>
                    <h3 className="font-display text-2xl sm:text-[1.75rem] font-normal leading-tight text-[var(--v2-headline)]">
                      {card.title.replace(/\.$/, '')}
                    </h3>
                  </div>
                  <a
                    href={card.learnMoreHref}
                    className="inline-flex shrink-0 items-center gap-1 font-mono text-[11px] text-[var(--v2-muted)] transition-colors hover:text-[var(--v2-accent)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] rounded-xs"
                  >
                    <span>Details</span>
                    <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </a>
                </div>

                <ul className="space-y-2 pl-7">
                  {card.items.map((item) => (
                    <li key={item} className="flex items-start gap-2.5 font-body text-sm leading-relaxed text-[var(--v2-muted)]">
                      <span className="mt-2 h-1 w-1 shrink-0 rounded-full bg-[var(--v2-muted)]" aria-hidden="true" />
                      <span>{item}</span>
                    </li>
                  ))}
                </ul>
              </article>
            ))}
          </div>
        </div>
      </Container>
    </div>
  );
};

export default Bento;
