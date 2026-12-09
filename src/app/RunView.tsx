import React, { useState } from 'react';
import { api, type Status } from './api';
import { Button, Card, Notice, inputCls } from './ui';
import { useEvents } from './hooks';
import { EventFeed } from './EventFeed';

const STATE_TEXT: Record<Status['state'], string> = {
  idle: 'Idle',
  running: 'Running',
  finished: 'Finished',
  stopped: 'Stopped by you',
  killed: 'Killed (Ctrl+Alt+K)',
  failsafe: 'Stopped by mouse failsafe',
  max_steps: 'Hit the step limit',
  error: 'Stopped with an error',
};

const PHASES = ['research', 'plan', 'build', 'done'];

export const RunView: React.FC<{ status: Status | null; refresh: () => void }> = ({ status, refresh }) => {
  const [idea, setIdea] = useState('');
  const [reply, setReply] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const running = status?.state === 'running';
  const events = useEvents(status?.run_id ?? null, running);

  const act = async (fn: () => Promise<unknown>) => {
    setErr(null);
    try {
      await fn();
      refresh();
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  const phaseIdx = PHASES.indexOf(status?.pipeline_phase ?? '');

  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_22rem]">
      <div className="min-w-0 space-y-5">
        <Card title="New run">
          <textarea
            className={`${inputCls} min-h-24`}
            placeholder="What should Hush build? e.g. An offline kanban board with SQLite"
            value={idea}
            onChange={(e) => setIdea(e.target.value)}
            disabled={running}
            aria-label="Project idea"
          />
          <div className="mt-3 flex flex-wrap gap-2">
            <Button tone="primary" disabled={running} onClick={() => act(() => api.start(idea))}>
              Start run
            </Button>
            <Button
              disabled={running || !status?.run_id}
              onClick={() => act(() => api.start('', status!.run_id!))}
              title="Continue the last run from its checkpoint"
            >
              Resume last
            </Button>
            <Button tone="danger" disabled={!running} onClick={() => act(api.stop)}>
              Stop
            </Button>
          </div>
          <p className="mt-3 text-xs text-text-muted">
            Emergency stop at any time: <kbd className="font-mono">Ctrl+Alt+K</kbd>, or slam the mouse into the top-left corner.
          </p>
          {err && <div className="mt-3"><Notice tone="error">{err}</Notice></div>}
        </Card>

        {status?.question && (
          <section className="rounded-[28px] border border-warning/60 bg-surface p-5 sm:p-6" role="alertdialog" aria-label="Hush needs you">
            <div className="section-label !text-warning">[ Hush needs you ]</div>
            <p className="mt-3 whitespace-pre-wrap text-sm">{status.question.message}</p>
            <form
              className="mt-4 flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                act(() => api.answer(reply)).then(() => setReply(''));
              }}
            >
              <input className={inputCls} value={reply} onChange={(e) => setReply(e.target.value)} placeholder="Your reply (or press Send to continue)" autoFocus />
              <Button tone="primary" type="submit">Send</Button>
            </form>
          </section>
        )}

        <Card title="Activity">
          <EventFeed events={events} />
        </Card>
      </div>

      <aside className="min-w-0 space-y-5">
        <Card title="Status">
          <p className={`text-lg font-medium ${status?.state === 'running' ? 'text-accent' : status?.state === 'error' ? 'text-danger' : ''}`}>
            {status ? STATE_TEXT[status.state] : 'Connecting…'}
          </p>
          {status?.idea && <p className="mt-1 text-sm text-text-muted">{status.idea}</p>}
          <dl className="mt-4 grid grid-cols-2 gap-y-2 text-sm">
            <dt className="text-text-muted">Run</dt>
            <dd className="font-mono text-xs">{status?.run_id ?? '—'}</dd>
            <dt className="text-text-muted">Step</dt>
            <dd>{status?.step ?? 0}</dd>
            <dt className="text-text-muted">Stage</dt>
            <dd className="font-mono text-xs">{status?.current_stage ?? status?.pipeline_phase ?? '—'}</dd>
            <dt className="text-text-muted">In-flight tool</dt>
            <dd className="font-mono text-xs text-accent">
              {status?.in_flight_tool?.tool ?? (running ? 'model turn' : '—')}
            </dd>
          </dl>
          <ol className="mt-4 flex gap-1" aria-label="Phase">
            {PHASES.map((p, i) => (
              <li key={p} className="flex-1">
                <div className={`h-1.5 rounded-full ${i <= phaseIdx ? 'bg-accent' : 'bg-surface-2'}`} />
                <span className="mt-1 block text-[10px] uppercase tracking-wider text-text-muted">{p}</span>
              </li>
            ))}
          </ol>
        </Card>
        <Card title="Console">
          <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words font-mono text-xs text-text-muted">
            {status?.console.length ? status.console.join('\n') : 'No output yet.'}
          </pre>
        </Card>
      </aside>
    </div>
  );
};
