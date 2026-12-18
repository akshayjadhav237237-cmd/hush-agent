import React from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { SerifItalic } from '@/v2/ui/SerifItalic';
import { COPY_V2 } from '@/v2/data/copy.v2';
import { OVERLAY_PREVIEW } from '@/v2/data/media';

/** What you see on screen while Hush works: the cursor, the control window and the controls that come with them. */
export const Watch: React.FC = () => {
  const c = COPY_V2.watch;
  return (
    <div className="w-full py-16 sm:py-24">
      <Container>
        <div className="max-w-3xl mb-10 sm:mb-14">
          <Eyebrow label={c.eyebrow} className="mb-4" />
          <h2 className="font-display font-medium text-3xl sm:text-4xl md:text-5xl text-[var(--v2-headline)] tracking-tight mb-4">
            {c.title.plain}
            <SerifItalic>{c.title.italic}</SerifItalic>
          </h2>
          <p className="font-body font-light text-base sm:text-lg text-[var(--v2-muted)] leading-relaxed">
            {c.paragraph}
          </p>
        </div>

        <figure className="mb-12 sm:mb-16">
          <div className="overflow-hidden rounded-[var(--v2-radius-card)] border border-[var(--v2-line)] bg-[var(--v2-card)]">
            <picture>
              <source
                media="(max-width: 640px)"
                srcSet={OVERLAY_PREVIEW.mobileSrc}
                width={OVERLAY_PREVIEW.mobileWidth}
                height={OVERLAY_PREVIEW.mobileHeight}
              />
              <img
                src={OVERLAY_PREVIEW.src}
                width={OVERLAY_PREVIEW.width}
                height={OVERLAY_PREVIEW.height}
                alt={c.imageAlt}
                loading="lazy"
                decoding="async"
                className="block h-auto w-full"
              />
            </picture>
          </div>
          <figcaption className="mt-3 text-xs sm:text-sm text-[var(--v2-muted)] font-body">{c.caption}</figcaption>
        </figure>

        <ul className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-x-8 gap-y-10">
          {c.features.map((f) => (
            <li key={f.title} className="border-t border-[var(--v2-line)] pt-5">
              <div className="flex items-baseline justify-between gap-3 mb-2">
                <h3 className="font-display font-medium text-lg text-[var(--v2-headline)] tracking-tight">{f.title}</h3>
                <code className="shrink-0 font-mono text-[11px] text-[var(--v2-accent)] bg-white/[0.04] border border-[var(--v2-line)] rounded-md px-2 py-0.5">
                  {f.code}
                </code>
              </div>
              <p className="font-body font-light text-sm text-[var(--v2-muted)] leading-relaxed">{f.text}</p>
            </li>
          ))}
        </ul>
      </Container>
    </div>
  );
};
