import React, { useRef, useEffect, useMemo } from 'react';
import { useReducedMotion } from '@/v2/ui/useReducedMotion';

export interface WordToken {
  word: string;
  isItalic?: boolean;
}

export interface WordRevealProps {
  tokens?: WordToken[];
  text?: string;
  className?: string;
}

function clamp01(value: number): number {
  return value < 0 ? 0 : value > 1 ? 1 : value;
}

// Lightweight scroll-linked word reveal (no Motion runtime on the critical path).
// Server and first client render always keep opacity: 1 / transform: none; scroll updates run only near the viewport.
export const WordReveal: React.FC<WordRevealProps> = ({
  tokens,
  text,
  className = '',
}) => {
  const containerRef = useRef<HTMLHeadingElement>(null);
  const wordsRef = useRef<(HTMLSpanElement | null)[]>([]);
  const reducedMotion = useReducedMotion();

  const parsedTokens: WordToken[] = useMemo(() => {
    if (tokens && tokens.length > 0) return tokens;
    if (text) {
      return text
        .trim()
        .split(/\s+/)
        .filter(Boolean)
        .map((w) => ({ word: w }));
    }
    return [];
  }, [tokens, text]);

  const total = parsedTokens.length;

  useEffect(() => {
    const container = containerRef.current;
    if (!container || typeof window === 'undefined') return;

    const resetStyles = () => {
      wordsRef.current.forEach((el) => {
        if (!el) return;
        el.style.opacity = '1';
        el.style.transform = 'none';
      });
    };

    if (reducedMotion) {
      resetStyles();
      return;
    }

    let rafId: number | null = null;
    let active = false;

    const applyProgress = () => {
      rafId = null;
      const rect = container.getBoundingClientRect();
      const vh = window.innerHeight || 1;
      // Mirrors offset: ['start 0.85', 'end 0.35']
      const span = vh * 0.5 + rect.height;
      const progress = span > 0 ? clamp01((vh * 0.85 - rect.top) / span) : 1;

      for (let i = 0; i < total; i++) {
        const el = wordsRef.current[i];
        if (!el) continue;
        const start = total > 1 ? (i / total) * 0.75 : 0;
        const end = Math.min(start + 0.25, 1);
        const t = end > start ? clamp01((progress - start) / (end - start)) : 1;
        el.style.opacity = t.toFixed(3);
        el.style.transform = t >= 1 ? 'none' : `translate3d(0, ${((1 - t) * 10).toFixed(2)}px, 0)`;
      }
    };

    const scheduleUpdate = () => {
      if (!active || rafId !== null) return;
      rafId = requestAnimationFrame(applyProgress);
    };

    const attach = () => {
      if (active) return;
      active = true;
      window.addEventListener('scroll', scheduleUpdate, { passive: true });
      window.addEventListener('resize', scheduleUpdate, { passive: true });
      scheduleUpdate();
    };

    const detach = () => {
      if (!active) return;
      active = false;
      window.removeEventListener('scroll', scheduleUpdate);
      window.removeEventListener('resize', scheduleUpdate);
      if (rafId !== null) {
        cancelAnimationFrame(rafId);
        rafId = null;
      }
    };

    if (typeof IntersectionObserver === 'undefined') {
      attach();
      return detach;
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
      observer.disconnect();
      detach();
    };
  }, [reducedMotion, total]);

  return (
    <h2
      ref={containerRef}
      className={`font-display font-bold leading-tight ${className}`}
    >
      {parsedTokens.map((token, index) => (
        <span
          key={`${token.word}-${index}`}
          ref={(el) => {
            wordsRef.current[index] = el;
          }}
          style={{
            opacity: 1,
            transform: 'none',
            fontFamily: token.isItalic ? 'var(--v2-font-italic), "Instrument Serif", Georgia, serif' : undefined,
          }}
          className={`inline-block ${index !== total - 1 ? 'mr-[0.28em]' : ''} ${
            token.isItalic
              ? 'font-italic-accent text-[var(--v2-accent)] italic font-normal tracking-normal'
              : 'text-[var(--v2-headline)] font-bold'
          }`}
        >
          {token.word}
        </span>
      ))}
    </h2>
  );
};
