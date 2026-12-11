import { useEffect, useRef, useState } from 'react';
import type { Status } from './api';

const BASE_TITLE = 'Hush — Control Panel';

export type AlertPermission = 'unsupported' | 'default' | 'granted' | 'denied';

const supported = () => typeof window !== 'undefined' && 'Notification' in window;

/**
 * Tells you when Hush needs you or a run ends, even if this tab is in the background:
 * the tab title changes, and a desktop notification appears if you have allowed them.
 */
export function useAttention(status: Status | null): { permission: AlertPermission; enable: () => void } {
  const [permission, setPermission] = useState<AlertPermission>(supported() ? (Notification.permission as AlertPermission) : 'unsupported');
  const lastQuestion = useRef<number | null>(null);
  const lastState = useRef<string | null>(null);

  const notify = (title: string, body: string) => {
    if (!supported() || Notification.permission !== 'granted' || !document.hidden) return;
    try {
      new Notification(title, { body, tag: 'hush' });
    } catch {
      /* some browsers refuse; the title still changes */
    }
  };

  useEffect(() => {
    document.title = status?.question ? '(!) Hush needs you' : BASE_TITLE;
    if (status?.question && status.question.seq !== lastQuestion.current) {
      lastQuestion.current = status.question.seq;
      notify('Hush needs you', status.question.message.slice(0, 160));
    }
    const state = status?.state ?? null;
    if (lastState.current === 'running' && state && state !== 'running') {
      const done = state === 'finished';
      notify(done ? 'Hush finished' : 'Hush stopped', done ? 'Your run is complete.' : `The run ended: ${state}. Open the report to see why.`);
    }
    lastState.current = state;
  }, [status]);

  const enable = () => {
    if (!supported()) return;
    void Notification.requestPermission().then((p) => setPermission(p as AlertPermission));
  };
  return { permission, enable };
}
