import React, { useEffect, useRef, useState } from 'react';
import { Button } from './ui';

const KEY = 'hush.welcomeSeen';

/** True when the first-visit tour has already been shown. If storage is blocked we assume yes, rather than nag every time. */
export function hasSeenWelcome(): boolean {
  try {
    return localStorage.getItem(KEY) === '1';
  } catch {
    return true;
  }
}

export function markWelcomeSeen(): void {
  try {
    localStorage.setItem(KEY, '1');
  } catch {
    /* ignore */
  }
}

const STEPS: { title: string; body: string }[] = [
  {
    title: 'Hush builds quietly.',
    body: 'Describe an app in a sentence. Hush plans it, researches it, builds it and checks its own work, and only stops you when a person is really needed: a login, a CAPTCHA, a missing key, an unclear choice.',
  },
  {
    title: 'Pick how it runs.',
    body: 'Demo is a safe simulation. API only builds with just your Gemini key and works on any computer. Real runs drive Claude, Gemini and Antigravity on your Windows desktop, visibly or in the background.',
  },
  {
    title: 'You stay in charge.',
    body: 'Pause, send a note, or stop at any time. Ctrl+Alt+K is the emergency stop. Every step is written to a tamper-evident log, and your keys stay in memory only.',
  },
  {
    title: 'Start with Setup.',
    body: 'The Setup tab checks what is missing and fixes most of it for you. Press ? at any time to open Help.',
  },
];

/** First-visit tour. A dialog with keyboard focus kept inside it; Escape closes it. */
export const Welcome: React.FC<{ onClose: (go?: 'setup' | 'run') => void }> = ({ onClose }) => {
  const [i, setI] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  const last = i === STEPS.length - 1;

  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    box.current?.querySelector<HTMLElement>('button[data-primary]')?.focus();
    return () => previous?.focus?.();
  }, []);

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') {
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key !== 'Tab' || !box.current) return;
    const items = Array.from(box.current.querySelectorAll<HTMLElement>('button:not([disabled])'));
    if (items.length === 0) return;
    const first = items[0];
    const end = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      end.focus();
    } else if (!e.shiftKey && document.activeElement === end) {
      e.preventDefault();
      first.focus();
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4" onKeyDown={onKeyDown}>
      <div
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-labelledby="welcome-title"
        className="w-full max-w-lg rounded-[28px] border border-border bg-surface p-6 shadow-2xl sm:p-8"
      >
        <div className="section-label">
          [ Welcome · {i + 1} / {STEPS.length} ]
        </div>
        <h2 id="welcome-title" className="mt-4 font-display text-3xl font-bold tracking-tight">
          {STEPS[i].title}
        </h2>
        <p className="mt-3 text-sm leading-relaxed text-text-muted">{STEPS[i].body}</p>
        <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
          <button type="button" onClick={() => onClose()} className="text-sm text-text-muted underline underline-offset-2 hover:text-text">
            Skip the tour
          </button>
          <div className="flex gap-2">
            {i > 0 && <Button onClick={() => setI(i - 1)}>Back</Button>}
            {last ? (
              <Button tone="primary" data-primary onClick={() => onClose('setup')}>
                Open Setup
              </Button>
            ) : (
              <Button tone="primary" data-primary onClick={() => setI(i + 1)}>
                Next
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
