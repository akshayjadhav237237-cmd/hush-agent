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
    const t = setInterval(refresh, 1000);
    return () => clearInterval(t);
  }, [refresh]);
  return { status, error, refresh };
}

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
        .liveEvents(last.current, runId)
        .then((batch) => {
          if (stop || batch.length === 0) return;
          last.current = batch[batch.length - 1].seq;
          setEvents((prev) => [...prev, ...batch]);
        })
        .catch(() => undefined);
    tick();
    if (!live) return () => void (stop = true);
    const t = setInterval(tick, 1000);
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
  retry: 'Retry',
  kill: 'Killed',
  failsafe_abort: 'Failsafe abort',
  finish: 'Finished',
  max_steps: 'Step limit reached',
  finish_rejected: 'Finish rejected',
  model_failure: 'Model failure',
  quota_exhausted: 'Quota reached',
  model_fallback: 'Model switched',
  plan_only_complete: 'Plan ready',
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
    case 'quota_exhausted':
      return f.model ? `Quota reached for ${s(f.model)}` : s(f.error);
    case 'model_fallback':
      return `Switched from ${s(f.from_model)} to ${s(f.to_model)}`;
    case 'finish':
      return s(f.summary);
    case 'checkpoint':
      return `step ${s(f.step)}`;
    default:
      return Object.keys(f).length ? s(f).slice(0, 200) : '';
  }
}

export type Tone = 'accent' | 'warn' | 'danger' | 'muted';
export function eventTone(e: string): Tone {
  if (e === 'gate' || e === 'limit' || e === 'model_fallback') return 'warn';
  if (['kill', 'failsafe_abort', 'max_steps', 'model_failure', 'quota_exhausted', 'finish_rejected'].includes(e)) return 'danger';
  if (['finish', 'run_start', 'resumed', 'plan_only_complete'].includes(e)) return 'accent';
  return 'muted';
}

export function eventTool(e: AuditEvent): string | null {
  const f = e.fields as Record<string, unknown>;
  return typeof f.tool === 'string' && f.tool.trim() ? f.tool.trim() : null;
}

export function eventStage(e: AuditEvent): string | null {
  const f = e.fields as Record<string, unknown>;
  const explicit = f.stage ?? f.pipeline_stage ?? f.phase;
  if (typeof explicit === 'string' && explicit.trim()) return explicit.trim();
  const tool = eventTool(e) ?? '';
  const args = JSON.stringify(f.args ?? '').toLowerCase();
  if (e.event === 'finish') return 'done';
  if (tool.startsWith('antigravity_') || tool === 'snapshot_project') return 'build';
  if (tool.startsWith('graph_')) return 'graph_review';
  if (args.includes('research_prompt') || args.includes('claude_bootstrap')) return 'research_prompt';
  if (args.includes('research_report') || args.includes('build_prompt_1')) {
    return tool === 'browser_send_artifact' || args.includes('build_prompt_1') ? 'build_spec' : 'deep_research';
  }
  return null;
}

export function eventOutcome(e: AuditEvent): string | null {
  const f = e.fields as Record<string, unknown>;
  if (e.event === 'tool_result') {
    const res = String(f.result ?? '');
    if (res.startsWith('BLOCKED:') || res.startsWith('ERROR:') || res.startsWith('FAILED:')) return 'blocked';
    return 'ok';
  }
  if (e.event === 'finish') return typeof f.status === 'string' ? f.status : 'done';
  if (['kill', 'failsafe_abort', 'gate_halt', 'max_steps', 'model_failure', 'quota_exhausted', 'finish_rejected'].includes(e.event)) {
    return e.event;
  }
  if (e.event === 'gate') return 'awaiting_human';
  return null;
}
