import React, { useRef, useEffect, useMemo } from 'react';
import { useReducedMotion } from '@/v2/ui/useReducedMotion';

export interface LineRevealProps {
  text: string;
  className?: string;
}

function clamp01(value: number): number {
  return value < 0 ? 0 : value > 1 ? 1 : value;
}

// Lightweight scroll-linked line reveal (no Motion runtime on the critical path).
// Measurement, fonts.ready, ResizeObserver, and scroll updates stay dormant until the paragraph nears the viewport.
export const LineReveal: React.FC<LineRevealProps> = ({ text, className = '' }) => {
  const containerRef = useRef<HTMLParagraphElement>(null);
  const wordsRef = useRef<(HTMLSpanElement | null)[]>([]);
  const linesMapRef = useRef<HTMLSpanElement[][]>([]);
  const reducedMotion = useReducedMotion();

  const words = useMemo(() => text.trim().split(/\s+/).filter(Boolean), [text]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || typeof window === 'undefined') return;

    const resetStyles = () => {
      wordsRef.current.forEach((w) => {
        if (w) w.style.opacity = '1';
      });
    };

    if (reducedMotion) {
      resetStyles();
      return;
    }

    let isUnmounted = false;
    let active = false;
    let measured = false;
    let measureRafId: number | null = null;
    let scrollRafId: number | null = null;
    let resizeObserver: ResizeObserver | null = null;

    const updateLineOpacities = () => {
      scrollRafId = null;
      const lines = linesMapRef.current;
      if (!measured || lines.length === 0) return;

      const rect = container.getBoundingClientRect();
      const vh = window.innerHeight || 1;
      // Mirrors offset: ['start 0.85', 'end 0.35']
      const span = vh * 0.5 + rect.height;
      const progress = span > 0 ? clamp01((vh * 0.85 - rect.top) / span) : 1;

      const totalLines = lines.length;
      for (let lineIdx = 0; lineIdx < totalLines; lineIdx++) {
        const start = totalLines > 1 ? (lineIdx / totalLines) * 0.7 : 0;
        const end = Math.min(start + 0.35, 1);
        const clamped = clamp01((progress - start) / (end - start));
        const opacity = (0.14 + clamped * 0.86).toFixed(3);
        const lineWords = lines[lineIdx];
        for (let j = 0; j < lineWords.length; j++) {
          lineWords[j].style.opacity = opacity;
        }
      }
    };

    const scheduleScrollUpdate = () => {
      if (!active || !measured || scrollRafId !== null) return;
      scrollRafId = requestAnimationFrame(updateLineOpacities);
    };

    const measureLines = () => {
      measureRafId = null;
      if (isUnmounted) return;
      const wordEls = wordsRef.current.filter(Boolean) as HTMLSpanElement[];
      if (wordEls.length === 0) return;

      // Read phase: capture all offsetTop values before mutating styles to avoid layout thrashing.
      const tops = wordEls.map((el) => el.offsetTop);

      const lines: HTMLSpanElement[][] = [];
      let currentLine: HTMLSpanElement[] = [];
      let currentTop = -1;

      for (let i = 0; i < wordEls.length; i++) {
        const top = tops[i];
        if (currentTop === -1 || Math.abs(top - currentTop) < 8) {
          currentLine.push(wordEls[i]);
          if (currentTop === -1) currentTop = top;
        } else {
          lines.push(currentLine);
          currentLine = [wordEls[i]];
          currentTop = top;
        }
      }
      if (currentLine.length > 0) lines.push(currentLine);

      linesMapRef.current = lines;
      measured = true;
      updateLineOpacities();
    };

    const scheduleMeasure = () => {
      if (!active || measureRafId !== null) return;
      measureRafId = requestAnimationFrame(measureLines);
    };

    const attach = () => {
      if (active) return;
      active = true;

      if (!measured) {
        if (document.fonts?.ready) {
          document.fonts.ready.then(() => {
            if (!isUnmounted && active) scheduleMeasure();
          });
        } else {
          scheduleMeasure();
        }
      } else {
        scheduleScrollUpdate();
      }

      if (!resizeObserver && typeof ResizeObserver !== 'undefined') {
        resizeObserver = new ResizeObserver(() => scheduleMeasure());
        resizeObserver.observe(container);
      }

      window.addEventListener('scroll', scheduleScrollUpdate, { passive: true });
      window.addEventListener('resize', scheduleMeasure, { passive: true });
    };

    const detach = () => {
      if (!active) return;
      active = false;
      window.removeEventListener('scroll', scheduleScrollUpdate);
      window.removeEventListener('resize', scheduleMeasure);
      if (measureRafId !== null) {
        cancelAnimationFrame(measureRafId);
        measureRafId = null;
      }
      if (scrollRafId !== null) {
        cancelAnimationFrame(scrollRafId);
        scrollRafId = null;
      }
    };

    if (typeof IntersectionObserver === 'undefined') {
      attach();
      return () => {
        isUnmounted = true;
        resizeObserver?.disconnect();
        detach();
      };
    }

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          attach();
        } else {
          detach();
        }
      },
      { rootMargin: '200px 0px' },
    );
    observer.observe(container);

    return () => {
      isUnmounted = true;
      observer.disconnect();
      resizeObserver?.disconnect();
      detach();
    };
  }, [reducedMotion]);

  return (
    <p
      ref={containerRef}
      className={`font-body text-[var(--v2-text)] leading-relaxed ${className}`}
    >
      {words.map((word, i) => (
        <span
          key={`${word}-${i}`}
          ref={(el) => {
            wordsRef.current[i] = el;
          }}
          className={`inline-block ${i < words.length - 1 ? 'mr-[0.28em]' : ''}`}
          style={{ opacity: 1 }}
        >
          {word}
        </span>
      ))}
    </p>
  );
};
