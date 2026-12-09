import React, { useEffect, useRef, useState } from 'react';
import type { AuditEvent } from './api';
import { eventDetail, eventLabel, eventOutcome, eventStage, eventTone, eventTool, type Tone } from './hooks';

const dot: Record<Tone, string> = {
  accent: 'bg-accent',
  warn: 'bg-warning',
  danger: 'bg-danger',
  muted: 'bg-grey',
};

const formatWallTime = (ts: string): string => {
  const d = new Date(ts);
  return Number.isNaN(d.getTime()) ? ts : d.toLocaleTimeString([], { hour12: false });
};

export const EventFeed: React.FC<{ events: AuditEvent[]; follow?: boolean }> = ({ events, follow = true }) => {
  const [showAll, setShowAll] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const shown = showAll ? events : events.filter((e) => e.event !== 'checkpoint' && e.event !== 'screenshot');
  useEffect(() => {
    if (follow) end.current?.scrollIntoView({ block: 'nearest' });
  }, [shown.length, follow]);

  return (
    <div>
      <label className="mb-2 flex items-center gap-2 text-xs text-text-muted">
        <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />
        Show checkpoints and screenshots
      </label>
      <ol className="max-h-[28rem] space-y-2 overflow-y-auto pr-1" aria-live="polite">
        {shown.length === 0 && <li className="text-sm text-text-muted">No events yet.</li>}
        {shown.map((e) => {
          const stage = eventStage(e);
          const tool = eventTool(e);
          const outcome = eventOutcome(e);
          return (
            <li key={e.seq} className="flex gap-3 text-sm">
              <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${dot[eventTone(e.event)]}`} />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-baseline gap-2">
                  <span className="font-medium">{eventLabel(e.event)}</span>
                  {stage && <span className="rounded bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] text-text-muted">{stage}</span>}
                  {tool && <span className="rounded bg-surface-2 px-1.5 py-0.5 font-mono text-[10px] text-accent">{tool}</span>}
                  {outcome && (
                    <span className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${outcome === 'blocked' || outcome === 'kill' || outcome === 'failsafe_abort' ? 'bg-danger/15 text-danger' : 'bg-surface-2 text-text-muted'}`}>
                      {outcome}
                    </span>
                  )}
                  <span className="font-mono text-xs text-text-muted">
                    {formatWallTime(e.ts)} (+{e.t.toFixed(1)}s)
                  </span>
                </div>
                <p className="whitespace-pre-wrap break-words text-text-muted">{eventDetail(e)}</p>
              </div>
            </li>
          );
        })}
        <div ref={end} />
      </ol>
    </div>
  );
};
