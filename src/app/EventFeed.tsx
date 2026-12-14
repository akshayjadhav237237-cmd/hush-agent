import React, { useEffect, useRef, useState } from 'react';
import type { AuditEvent } from './api';
import { eventDetail, eventLabel, eventTone, type Tone } from './hooks';

const dot: Record<Tone, string> = {
  accent: 'bg-accent',
  warn: 'bg-warning',
  danger: 'bg-danger',
  muted: 'bg-grey',
};

const MAX_SHOWN = 500;

export const EventFeed: React.FC<{ events: AuditEvent[]; follow?: boolean }> = ({ events, follow = true }) => {
  const [showAll, setShowAll] = useState(false);
  const listRef = useRef<HTMLOListElement>(null);
  const visible = showAll ? events : events.filter((e) => e.event !== 'checkpoint' && e.event !== 'screenshot');
  const shown = visible.slice(-MAX_SHOWN); // keep the DOM small on very long runs
  useEffect(() => {
    // Scroll only the feed container, never the page window.
    if (follow && listRef.current && shown.length > 0) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [shown.length, follow]);

  return (
    <div>
      <label className="mb-2 flex items-center gap-2 text-xs text-text-muted">
        <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} />
        Show checkpoints and screenshots
      </label>
      <ol ref={listRef} className="max-h-[28rem] space-y-2 overflow-y-auto pr-1" aria-live="polite">
        {shown.length === 0 && <li className="text-sm text-text-muted">No events yet.</li>}
        {shown.map((e) => (
          <li key={e.seq} className="flex gap-3 text-sm">
            <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${dot[eventTone(e.event)]}`} />
            <div className="min-w-0 flex-1">
              <div className="flex items-baseline gap-2">
                <span className="font-medium">{eventLabel(e.event)}</span>
                <span className="font-mono text-xs text-text-muted">+{e.t.toFixed(1)}s</span>
              </div>
              <p className="whitespace-pre-wrap break-words text-text-muted">{eventDetail(e)}</p>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
};
