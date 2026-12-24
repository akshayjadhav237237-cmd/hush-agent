import React, { useRef } from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { SerifItalic } from '@/v2/ui/SerifItalic';
import { COPY_V2 } from '@/v2/data/copy.v2';
import { useScroll, motion, useTransform } from 'motion/react';
import { useReducedMotion } from '@/v2/ui/useReducedMotion';

export const How: React.FC = () => {
  const containerRef = useRef<HTMLDivElement>(null);
  const reducedMotion = useReducedMotion();

  const { scrollYProgress } = useScroll({
    target: containerRef,
    offset: ['start 0.85', 'end 0.4'],
  });

  const progressHeight = useTransform(scrollYProgress, [0, 1], ['0%', '100%']);

  return (
    <div ref={containerRef} className="w-full border-b border-[var(--v2-line)] py-20 sm:py-28">
      <Container>
        <div className="mb-14 sm:mb-20 grid grid-cols-1 lg:grid-cols-12 gap-6 lg:items-end">
          <div className="lg:col-span-7">
            <Eyebrow label={COPY_V2.how.eyebrow} className="mb-4" />
            <h2 className="font-display text-4xl sm:text-5xl font-normal leading-[1.05] text-[var(--v2-headline)]">
              {COPY_V2.how.title.plain}
              <SerifItalic>{COPY_V2.how.title.italic}</SerifItalic>
            </h2>
          </div>
          <p className="lg:col-span-5 max-w-md font-body text-base leading-relaxed text-[var(--v2-muted)] lg:justify-self-end">
            {COPY_V2.how.paragraph}
          </p>
        </div>

        {/* Asymmetric editorial step list with scroll-linked hairline */}
        <div className="relative pl-7 sm:pl-12">
          <div className="absolute left-[7px] sm:left-[11px] top-3 bottom-3 w-px bg-[var(--v2-line)] pointer-events-none" />
          <motion.div
            style={{ height: reducedMotion ? '100%' : progressHeight }}
            className="absolute left-[7px] sm:left-[11px] top-3 w-px bg-[var(--v2-accent)] origin-top pointer-events-none"
          />

          <ol className="divide-y divide-[var(--v2-line)] border-y border-[var(--v2-line)]">
            {COPY_V2.how.phases.map((item, idx) => {
              const stepNum = `0${idx + 1}`;

              const row = (
                <div className="grid grid-cols-1 md:grid-cols-12 gap-4 md:gap-8 py-9 sm:py-11 items-baseline">
                  <div className="md:col-span-2 flex items-baseline gap-3">
                    <span className="font-display text-4xl sm:text-5xl leading-none text-[var(--v2-muted)]/60">
                      {stepNum}
                    </span>
                  </div>

                  <div className="md:col-span-4">
                    <span className="inline-block font-mono text-[11px] uppercase tracking-[0.14em] text-[var(--v2-accent)] mb-2">
                      {item.tool}
                    </span>
                    <h3 className="font-display text-2xl sm:text-3xl font-normal leading-tight text-[var(--v2-headline)]">
                      {item.title}
                    </h3>
                  </div>

                  <div className="md:col-span-6">
                    <p className="font-body text-sm sm:text-base leading-relaxed text-[var(--v2-muted)]">
                      {item.description}
                    </p>
                  </div>
                </div>
              );

              return (
                <li key={item.title} className="relative">
                  <span
                    className="absolute -left-[25px] sm:-left-[41px] top-12 flex h-3 w-3 items-center justify-center rounded-full border border-[var(--v2-line-strong)] bg-[var(--v2-bg)]"
                    aria-hidden="true"
                  >
                    <span className="h-1.5 w-1.5 rounded-full bg-[var(--v2-accent)]" />
                  </span>

                  {reducedMotion ? (
                    row
                  ) : (
                    <motion.div
                      initial={{ opacity: 0, y: 16 }}
                      whileInView={{ opacity: 1, y: 0 }}
                      viewport={{ once: true, margin: '-80px' }}
                      transition={{ duration: 0.45, delay: idx * 0.08, ease: [0.21, 0.47, 0.32, 0.98] }}
                    >
                      {row}
                    </motion.div>
                  )}
                </li>
              );
            })}
          </ol>
        </div>
      </Container>
    </div>
  );
};
