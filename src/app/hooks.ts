import { useCallback, useEffect, useRef, useState } from 'react';
import { api, type AuditEvent, type Status } from './api';

/** Poll the run status every second. */
export function useStatus(): { status: Status | null; error: string | null; refresh: () => void } {
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(() => {
    api
      .status()
      .then((s) => {
        setStatus(s);
        setError(null);
      })
      .catch((e: Error) => setError(e.message));
  }, []);
  useEffect(() => {
    refresh();
    // Poll once a second, but not while the tab is hidden.
    const t = setInterval(() => {
      if (!document.hidden) refresh();
    }, 1000);
    return () => clearInterval(t);
  }, [refresh]);
  return { status, error, refresh };
}

const MAX_EVENTS = 2000;

/** Incrementally load the audit events of one run. */
export function useEvents(runId: string | null, live: boolean): AuditEvent[] {
  const [events, setEvents] = useState<AuditEvent[]>([]);
  const last = useRef(0);
  useEffect(() => {
    setEvents([]);
    last.current = 0;
  }, [runId]);
  useEffect(() => {
    if (!runId) return;
    let stop = false;
    const tick = () =>
      api
        .events(runId, last.current)
        .then((batch) => {
          if (stop || batch.length === 0) return;
          last.current = batch[batch.length - 1].seq;
          setEvents((prev) => [...prev, ...batch].slice(-MAX_EVENTS));
        })
        .catch(() => undefined);
    tick();
    if (!live) return () => void (stop = true);
    const t = setInterval(() => {
      if (!document.hidden) tick();
    }, 1000);
    return () => {
      stop = true;
      clearInterval(t);
    };
  }, [runId, live]);
  return events;
}

const LABELS: Record<string, string> = {
  run_start: 'Run started',
  resumed: 'Run resumed',
  model_text: 'Model',
  tool_call: 'Tool call',
  tool_result: 'Tool result',
  screenshot: 'Screenshot',
  gate: 'Needs attention',
  limit: 'Usage limit',
  switch: 'Account switch',
  checkpoint: 'Checkpoint',
  retry: 'Model busy, waiting',
  kill: 'Killed',
  failsafe_abort: 'Failsafe abort',
  finish: 'Finished',
  max_steps: 'Step limit reached',
  finish_rejected: 'Finish rejected',
  model_failure: 'Model failure',
  plan_only_complete: 'Plan ready',
  human_note: 'You said',
  paused: 'Paused',
  resumed_from_pause: 'Resumed',
  stuck: 'Stuck',
  budget_warning: 'Budget warning',
  budget_exceeded: 'Budget exceeded',
};

export const eventLabel = (e: string): string => LABELS[e] ?? e;

export function eventDetail(e: AuditEvent): string {
  const f = e.fields as Record<string, unknown>;
  const s = (v: unknown) => (typeof v === 'string' ? v : v === undefined ? '' : JSON.stringify(v));
  switch (e.event) {
    case 'run_start':
      return s(f.idea);
    case 'tool_call':
      return `${s(f.tool)}(${s(f.args).slice(0, 160)})`;
    case 'tool_result':
      return `${s(f.tool)} → ${s(f.result).slice(0, 200)}`;
    case 'model_text':
      return s(f.text);
    case 'gate':
      return `${s(f.trigger)}: ${s(f.reason)}`;
    case 'finish':
      return s(f.summary);
    case 'human_note':
      return s(f.text);
    case 'budget_warning':
      return s(f.message) || 'Usage is approaching the configured limit.';
    case 'budget_exceeded':
      return s(f.reason) || 'Stopped at the configured limit (exit code 9).';
    case 'retry': {
      const wait = f.total_wait !== undefined ? ` (total ${s(f.total_wait)}s)` : '';
      return `The model is busy, waiting ${s(f.delay)}s${wait} before retrying ${s(f.model)}.`;
    }
    case 'checkpoint':
      return `step ${s(f.step)}`;
    default:
      return Object.keys(f).length ? s(f).slice(0, 200) : '';
  }
}

export type Tone = 'accent' | 'warn' | 'danger' | 'muted';
export function eventTone(e: string): Tone {
  if (e === 'gate' || e === 'limit' || e === 'budget_warning' || e === 'paused') return 'warn';
  if (['kill', 'failsafe_abort', 'max_steps', 'model_failure', 'finish_rejected', 'budget_exceeded'].includes(e)) return 'danger';
  if (['finish', 'run_start', 'resumed', 'resumed_from_pause', 'plan_only_complete'].includes(e)) return 'accent';
  return 'muted';
}
