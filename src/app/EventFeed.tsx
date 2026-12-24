import React, { useEffect, useRef, useState } from 'react';
import type { AuditEvent } from './api';
import { eventDetail, eventLabel, eventTone, type Tone } from './hooks';
import { describe } from './LiveView';

const badgeStyle: Record<Tone, string> = {
  accent: 'border-accent/40 text-accent',
  warn: 'border-warning/50 text-warning',
  danger: 'border-danger/50 text-danger',
  muted: 'border-border text-text-muted',
};

const dotStyle: Record<Tone, string> = {
  accent: 'bg-accent',
  warn: 'bg-warning',
  danger: 'bg-danger',
  muted: 'bg-grey',
};

const statusText: Record<string, string> = {
  run_start: 'started',
  resumed: 'resumed',
  resumed_from_pause: 'resumed',
  finish: 'done',
  plan_only_complete: 'done',
  gate: 'waiting',
  paused: 'paused',
  limit: 'warn',
  budget_warning: 'warn',
  budget_exceeded: 'budget hit',
  retry: 'retrying',
  stuck: 'warn',
  kill: 'stopped',
  failsafe_abort: 'stopped',
  max_steps: 'limit',
  model_failure: 'error',
  finish_rejected: 'error',
  tool_call: 'running',
  tool_result: 'ok',
};

const MAX_SHOWN = 500;

function formatClock(ts: string): string {
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

function stepTool(e: AuditEvent): string | null {
  const raw = e.fields.tool;
  return typeof raw === 'string' && raw.trim() ? raw.trim() : null;
}

function stepSummary(e: AuditEvent): string {
  if (e.event === 'tool_call') {
    const tool = stepTool(e);
    const args = (e.fields.args ?? {}) as Record<string, unknown>;
    if (tool) return describe(tool, args);
  }
  return eventDetail(e);
}

export const EventFeed: React.FC<{ events: AuditEvent[]; follow?: boolean }> = ({ events, follow = true }) => {
  const [showAll, setShowAll] = useState(false);
  const [autoFollow, setAutoFollow] = useState(follow);
  const listRef = useRef<HTMLOListElement>(null);

  const visible = showAll ? events : events.filter((e) => e.event !== 'checkpoint' && e.event !== 'screenshot');
  const shown = visible.slice(-MAX_SHOWN);

  useEffect(() => {
    if (autoFollow && listRef.current && shown.length > 0) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [shown.length, autoFollow]);

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3 text-xs text-text-muted">
        <label className="flex cursor-pointer items-center gap-2">
          <input
            type="checkbox"
            checked={showAll}
            onChange={(e) => setShowAll(e.target.checked)}
            className="accent-[var(--accent)]"
          />
          Show checkpoints and screenshots
        </label>
        <label className="flex cursor-pointer items-center gap-2">
          <input
            type="checkbox"
            checked={autoFollow}
            onChange={(e) => setAutoFollow(e.target.checked)}
            className="accent-[var(--accent)]"
          />
          Follow latest step
        </label>
      </div>

      <ol
        ref={listRef}
        className="max-h-[32rem] space-y-2.5 overflow-y-auto pr-1"
        aria-live="polite"
        aria-label="Run timeline"
      >
        {shown.length === 0 && (
          <li className="rounded-2xl border border-dashed border-border px-4 py-8 text-center text-sm text-text-muted">
            No steps recorded yet. Start a run to see each action appear here.
          </li>
        )}

        {shown.map((e) => {
          const tone = eventTone(e.event);
          const tool = stepTool(e);
          const summary = stepSummary(e);
          const clock = formatClock(e.ts);
          const badge = statusText[e.event] ?? 'info';

          return (
            <li
              key={e.seq}
              className="rounded-2xl border border-border bg-bg/60 px-4 py-3 transition-colors hover:border-border-strong"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className={`h-2 w-2 shrink-0 rounded-full ${dotStyle[tone]}`} aria-hidden="true" />
                  <span className="text-sm font-medium text-text">{eventLabel(e.event)}</span>
                  <span className={`rounded-full border px-2 py-0.5 font-mono text-[10px] uppercase tracking-wider ${badgeStyle[tone]}`}>
                    {badge}
                  </span>
                  {tool && (
                    <code className="rounded-md border border-border bg-surface-2 px-1.5 py-0.5 font-mono text-[11px] text-text-muted">
                      {tool}
                    </code>
                  )}
                </div>
                <span className="shrink-0 font-mono text-[11px] text-text-muted">
                  +{e.t.toFixed(1)}s{clock ? ` · ${clock}` : ''}
                </span>
              </div>
              {summary && (
                <p className="mt-1.5 whitespace-pre-wrap break-words text-sm leading-relaxed text-text-muted">
                  {summary}
                </p>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
};
