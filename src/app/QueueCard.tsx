import React from 'react';
import { Button, Card } from './ui';

/** Ideas waiting for their turn. While the queue is on, each finished run starts the next idea. */
export const QueueCard: React.FC<{
  queue: string[];
  on: boolean;
  running: boolean;
  message: string | null;
  onToggle: () => void;
  onRemove: (index: number) => void;
  onClear: () => void;
}> = ({ queue, on, running, message, onToggle, onRemove, onClear }) => {
  if (queue.length === 0 && !message) return null;
  return (
    <Card
      title={`Queue (${queue.length})`}
      right={
        <div className="flex gap-2">
          <Button tone={on ? 'danger' : 'ghost'} disabled={queue.length === 0 && !on} onClick={onToggle}>
            {on ? 'Pause queue' : running ? 'Run queue after this' : 'Run queue'}
          </Button>
          <Button disabled={queue.length === 0 || on} onClick={onClear}>
            Clear
          </Button>
        </div>
      }
    >
      {message && <p role="status" className="mb-3 text-sm text-text-muted">{message}</p>}
      <ol className="space-y-2">
        {queue.map((idea, i) => (
          <li key={`${i}-${idea.slice(0, 24)}`} className="flex items-start justify-between gap-3 rounded-2xl border border-border-subtle p-3">
            <span className="min-w-0 text-sm">
              <span className="mr-2 font-mono text-xs text-text-muted">{i + 1}.</span>
              <span className="break-words">{idea.length > 160 ? `${idea.slice(0, 160)}…` : idea}</span>
            </span>
            <button
              type="button"
              disabled={on && i === 0 && running}
              onClick={() => onRemove(i)}
              aria-label={`Remove queued idea ${i + 1}`}
              className="shrink-0 text-xs text-text-muted underline underline-offset-2 hover:text-danger disabled:opacity-40"
            >
              Remove
            </button>
          </li>
        ))}
      </ol>
      <p className="mt-3 text-xs text-text-muted">
        The queue runs while this page stays open. If a run does not finish well, the queue pauses so you can look at it first.
      </p>
    </Card>
  );
};
