import React, { useEffect, useState } from 'react';
import { api, type ScreenshotPayload, type Status } from './api';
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
  const [answeredSeq, setAnsweredSeq] = useState<number | null>(null);
  const [submittingAnswer, setSubmittingAnswer] = useState(false);
  const [stopping, setStopping] = useState(false);
  const [shot, setShot] = useState<ScreenshotPayload | null>(null);
  const running = status?.state === 'running';
  const events = useEvents(status?.run_id ?? null, running);

  useEffect(() => {
    let stop = false;
    const pull = () => {
      api
        .screenshot(status?.run_id ?? null)
        .then((p) => {
          if (!stop) setShot(p);
        })
        .catch(() => undefined);
    };
    pull();
    if (!shot?.enabled && !running) return () => void (stop = true);
    const t = setInterval(pull, 2000);
    return () => {
      stop = true;
      clearInterval(t);
    };
  }, [status?.run_id, running, shot?.enabled]);

  const activeQuestionSeq = status?.question?.seq ?? null;
  const questionKind =
    status?.question?.kind ??
    status?.question_kind ??
    (status?.question?.message &&
    /(?:\(\s*yes\s*\/\s*no\s*\)|\[\s*y\s*\/\s*n\s*\]|approve proceeding\?|has it completed\?|^approve\b|^confirm\b)/i.test(
      status.question.message,
    ) &&
    !/(?:how should i proceed|needs_human|which\b|how long\b|what should\b)/i.test(status.question.message)
      ? 'approval'
      : 'text');
  useEffect(() => {
    if (activeQuestionSeq === null) {
      setAnsweredSeq(null);
      setSubmittingAnswer(false);
    } else if (answeredSeq !== null && answeredSeq !== activeQuestionSeq) {
      setAnsweredSeq(null);
      setSubmittingAnswer(false);
    }
  }, [activeQuestionSeq, answeredSeq]);

  const act = async (fn: () => Promise<unknown>) => {
    setErr(null);
    try {
      await fn();
      refresh();
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  const sendAnswer = async (text: string) => {
    if (activeQuestionSeq === null || submittingAnswer || answeredSeq === activeQuestionSeq) return;
    setSubmittingAnswer(true);
    setErr(null);
    try {
      await api.answer(text);
      setAnsweredSeq(activeQuestionSeq);
      setReply('');
      refresh();
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setSubmittingAnswer(false);
    }
  };

  const gateLocked = activeQuestionSeq !== null && (submittingAnswer || answeredSeq === activeQuestionSeq);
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
            <Button
              tone="danger"
              disabled={!running || stopping}
              onClick={() => {
                setStopping(true);
                act(api.stop).finally(() => setStopping(false));
              }}
            >
              {stopping ? 'Stopping…' : 'Stop'}
            </Button>
          </div>
          <p className="mt-3 text-xs text-text-muted">
            Emergency stop at any time: <kbd className="font-mono">Ctrl+Alt+K</kbd>, or slam the mouse into the top-left corner.
          </p>
          {err && <div className="mt-3"><Notice tone="error">{err}</Notice></div>}
        </Card>

        {status?.question && (
          <section className="rounded-[28px] border border-warning/60 bg-surface p-5 sm:p-6" role="alertdialog" aria-label="Hush needs you">
            <div className="section-label !text-warning">[ Hush needs you · Gate #{status.question.seq} ]</div>
            <p className="mt-3 whitespace-pre-wrap text-sm">{status.question.message}</p>
            {questionKind === 'approval' && (
              <div className="mt-4 flex flex-wrap items-center gap-2">
                <Button
                  tone="primary"
                  disabled={gateLocked}
                  onClick={() => void sendAnswer('y')}
                >
                  Approve
                </Button>
                <Button
                  tone="danger"
                  disabled={gateLocked}
                  onClick={() => void sendAnswer('n')}
                >
                  Deny
                </Button>
                {answeredSeq === status.question.seq && (
                  <span className="font-mono text-xs text-text-muted">Response sent</span>
                )}
              </div>
            )}
            <form
              className="mt-3 flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                if (reply.trim()) void sendAnswer(reply);
              }}
            >
              <input
                className={inputCls}
                value={reply}
                onChange={(e) => setReply(e.target.value)}
                disabled={gateLocked}
                data-testid={questionKind === 'approval' ? 'approval-custom-reply' : 'open-gate-reply'}
                placeholder={
                  questionKind === 'approval'
                    ? 'Or enter a custom reply and press Send'
                    : 'Type your reply or instructions for Hush and press Send'
                }
              />
              <Button tone={questionKind === 'approval' ? 'ghost' : 'primary'} type="submit" disabled={gateLocked || !reply.trim()}>
                Send
              </Button>
              {questionKind !== 'approval' && answeredSeq === status.question.seq && (
                <span className="self-center font-mono text-xs text-text-muted">Response sent</span>
              )}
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
            <dt className="text-text-muted">Exit code</dt>
            <dd className="font-mono text-xs" data-testid="run-exit-code">
              {status?.exit_code !== null && status?.exit_code !== undefined ? status.exit_code : '—'}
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
        <Card title="Last screenshot (opt-in)">
          <label className="flex items-center gap-2 text-xs text-text-muted">
            <input
              type="checkbox"
              checked={Boolean(shot?.enabled)}
              onChange={(e) => {
                const next = e.target.checked;
                void api.toggleScreenshots(next).then(setShot).catch(() => undefined);
              }}
            />
            Show last saved run screenshot
          </label>
          <p className="mt-2 rounded-lg border border-warning/30 bg-warning/10 px-2.5 py-1.5 text-[11px] text-warning">
            {shot?.notice ?? 'Last saved run screenshot only (may contain private data).'}
          </p>
          {shot?.enabled && (
            <div className="mt-3">
              {shot.available && shot.data_url ? (
                <img
                  src={shot.data_url}
                  alt="Latest saved run screenshot"
                  className="w-full rounded-lg border border-border object-contain"
                />
              ) : (
                <p className="text-xs text-text-muted">No saved screenshot artifact yet.</p>
              )}
            </div>
          )}
        </Card>
      </aside>
    </div>
  );
};
