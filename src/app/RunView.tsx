import React, { useEffect, useRef, useState } from 'react';
import { api, type Settings, type Status } from './api';
import { Button, Card, Notice, inputCls } from './ui';
import { useEvents } from './hooks';
import { EventFeed } from './EventFeed';
import { LiveView } from './LiveView';
import { ReportCard } from './ReportCard';
import { deleteMyTemplate, loadMyTemplates, saveMyTemplate } from './myTemplates';
import { TEMPLATES, type Template } from './templates';
import { ArtifactsCard, ProjectCard } from './ResultsCards';
import { QueueCard } from './QueueCard';
import { enqueue, loadQueue, saveQueue } from './queue';

const STATE_TEXT: Record<Status['state'], string> = {
  idle: 'Idle',
  running: 'Running',
  finished: 'Finished',
  stopped: 'Stopped by you',
  killed: 'Killed (Ctrl+Alt+K)',
  failsafe: 'Stopped by mouse failsafe',
  max_steps: 'Hit the step limit',
  stuck: 'Stopped: agent was stuck',
  budget: 'Usage limit reached',
  error: 'Stopped with an error',
};

const PHASES = ['research', 'plan', 'build', 'done'];

type Mode = 'demo' | 'visible' | 'background' | 'api';

const MODES: { id: Mode; label: string; help: string }[] = [
  { id: 'demo', label: 'Demo', help: 'Simulated desktop. Safe to try. Nothing real is opened or built.' },
  { id: 'api', label: 'API only', help: 'No desktop, browser or other websites. Hush builds the project with the official Gemini API alone, in its own folder, and works on any computer. Needs only your Gemini key.' },
  { id: 'visible', label: 'Real, visible', help: 'Real browser and Antigravity windows on screen. Keep your hands off the mouse and keyboard.' },
  { id: 'background', label: 'Real, background', help: 'Claude and Gemini work in a hidden browser and Antigravity is minimized, so you can keep working.' },
];

const modeOf = (s: Settings): Mode => (s.engine === 'api' ? 'api' : s.demo ? 'demo' : s.background ? 'background' : 'visible');

export const RunView: React.FC<{ status: Status | null; refresh: () => void }> = ({ status, refresh }) => {
  const [idea, setIdea] = useState('');
  const [reply, setReply] = useState('');
  const [note, setNote] = useState('');
  const [brief, setBrief] = useState<string | null>(null);
  const [mine, setMine] = useState<Template[]>(() => loadMyTemplates());
  const [saving, setSaving] = useState(false);
  const [tplName, setTplName] = useState('');
  const [refining, setRefining] = useState(false);
  const [noteMsg, setNoteMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [settings, setSettings] = useState<Settings | null>(null);
  const [queue, setQueue] = useState<string[]>(() => loadQueue());
  const [queueOn, setQueueOn] = useState(false);
  const [queueMsg, setQueueMsg] = useState<string | null>(null);
  const starting = useRef<{ before: string | null } | null>(null);
  const lastState = useRef<Status['state'] | null>(null);
  const running = status?.state === 'running';
  const events = useEvents(status?.run_id ?? null, running);

  useEffect(() => {
    saveQueue(queue);
  }, [queue]);

  // The queue: when a run ends well, start the next idea. Anything else pauses it so you can look first.
  useEffect(() => {
    const state = status?.state ?? null;
    const prev = lastState.current;
    lastState.current = state;
    if (starting.current) {
      // Wait until the run we just asked for shows up, so the same idea is never started twice.
      if (state === 'running' || (status?.run_id ?? null) !== starting.current.before) starting.current = null;
      return;
    }
    if (!queueOn || !state || state === 'running') return;
    if (prev === 'running' && state !== 'finished') {
      setQueueOn(false);
      setQueueMsg(`Queue paused: the last run ended with "${STATE_TEXT[state]}". Look at its report, then press Run queue.`);
      return;
    }
    if (queue.length === 0) {
      setQueueOn(false);
      setQueueMsg('Queue finished.');
      return;
    }
    const [next, ...rest] = queue;
    starting.current = { before: status?.run_id ?? null };
    setQueueMsg(null);
    api
      .start(next)
      .then(() => {
        setQueue(rest);
        refresh();
      })
      .catch((e: Error) => {
        starting.current = null;
        setQueueOn(false);
        setQueueMsg(`Queue paused: ${e.message}`);
      });
  }, [status, queueOn, queue, refresh]);

  const act = async (fn: () => Promise<unknown>) => {
    setErr(null);
    try {
      await fn();
      refresh();
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  useEffect(() => {
    api.settings().then((r) => setSettings(r.settings)).catch(() => undefined);
  }, []);

  const chooseMode = async (m: Mode) => {
    if (!settings) return;
    const next: Settings = { ...settings, engine: m === 'api' ? 'api' : 'desktop', demo: m === 'demo', background: m === 'background' };
    setSettings(next);
    try {
      await api.saveSettings(next);
    } catch (e) {
      setErr((e as Error).message);
    }
  };

  const mode = settings ? modeOf(settings) : null;
  const needsIdea = mode !== 'demo' && idea.trim() === '';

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
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.ctrlKey || e.metaKey) && !running && !needsIdea) {
                e.preventDefault();
                void act(() => api.start(idea));
              }
            }}
            disabled={running}
            aria-label="Project idea"
          />
          <div className="mt-2 flex flex-wrap items-center gap-3">
            <Button
              disabled={running || refining || idea.trim() === ''}
              onClick={async () => {
                setRefining(true);
                setErr(null);
                try {
                  setBrief((await api.refineIdea(idea)).brief);
                } catch (e) {
                  setErr((e as Error).message);
                }
                setRefining(false);
              }}
            >
              {refining ? 'Thinking…' : 'Improve my idea'}
            </Button>
            <span className="text-xs text-text-muted">Turns a rough idea into a clear brief you can edit.</span>
          </div>
          {brief && (
            <div className="mt-3 rounded-2xl border border-accent/40 p-4">
              <p className="whitespace-pre-wrap text-sm">{brief}</p>
              <div className="mt-3 flex gap-2">
                <Button
                  onClick={() => {
                    setIdea(brief);
                    setBrief(null);
                  }}
                >
                  Use this
                </Button>
                <Button onClick={() => setBrief(null)}>Dismiss</Button>
              </div>
            </div>
          )}
          <div className="mt-4">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <div className="section-label">[ Start from a template ]</div>
              {!saving ? (
                <button
                  type="button"
                  disabled={running || idea.trim() === ''}
                  onClick={() => setSaving(true)}
                  className="text-xs text-text-muted underline underline-offset-2 hover:text-accent disabled:opacity-40"
                >
                  Save my idea as a template
                </button>
              ) : (
                <form
                  className="flex items-center gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    setMine(saveMyTemplate(tplName, idea));
                    setTplName('');
                    setSaving(false);
                  }}
                >
                  <input
                    className={`${inputCls} !w-48 !py-1 text-xs`}
                    value={tplName}
                    onChange={(e) => setTplName(e.target.value)}
                    placeholder="Template name"
                    aria-label="Template name"
                    maxLength={60}
                    autoFocus
                  />
                  <Button type="submit" disabled={tplName.trim() === ''}>Save</Button>
                  <Button type="button" onClick={() => setSaving(false)}>Cancel</Button>
                </form>
              )}
            </div>
            <div className="grid gap-2 sm:grid-cols-2" aria-label="Templates">
              {[...mine, ...TEMPLATES].map((t) => (
                <button
                  key={t.id}
                  type="button"
                  disabled={running}
                  onClick={() => setIdea(t.prompt)}
                  className={`rounded-2xl border px-4 py-3 text-left transition disabled:opacity-40 ${
                    idea === t.prompt ? 'border-accent' : 'border-white/10 hover:border-white/25'
                  }`}
                >
                  <span className="block text-sm font-medium">{t.title}</span>
                  <span className="block text-xs text-text-muted">{t.blurb}</span>
                  {t.id.startsWith('mine-') && (
                    <span
                      role="button"
                      tabIndex={0}
                      aria-label={`Delete template ${t.title}`}
                      className="mt-1 inline-block text-[11px] text-text-muted underline underline-offset-2 hover:text-danger"
                      onClick={(e) => {
                        e.stopPropagation();
                        setMine(deleteMyTemplate(t.id));
                      }}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') {
                          e.stopPropagation();
                          setMine(deleteMyTemplate(t.id));
                        }
                      }}
                    >
                      Delete
                    </span>
                  )}
                </button>
              ))}
            </div>
          </div>
          <fieldset className="mt-4" disabled={running || !mode}>
            <legend className="section-label mb-2">[ How to run ]</legend>
            <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="How to run">
              {MODES.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  role="radio"
                  aria-checked={mode === m.id}
                  onClick={() => chooseMode(m.id)}
                  className={`min-h-11 rounded-full border px-4 py-1.5 text-sm transition disabled:opacity-40 sm:min-h-0 ${
                    mode === m.id ? 'border-accent bg-accent font-medium text-accent-contrast' : 'border-white/15 text-text-muted hover:text-text'
                  }`}
                >
                  {m.label}
                </button>
              ))}
            </div>
            <p className="mt-2 min-h-[1rem] text-xs text-text-muted">
              {(mode ? MODES.find((m) => m.id === mode)?.help : MODES[0].help) ?? ''}
            </p>
          </fieldset>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button
              tone="primary"
              disabled={running || needsIdea}
              title={needsIdea ? 'Describe what to build first' : undefined}
              onClick={() => act(() => api.start(idea))}
            >
              Start run
            </Button>
            <Button
              disabled={idea.trim() === ''}
              onClick={() => {
                setQueue(enqueue(queue, idea));
                setIdea('');
              }}
              title="Keep this idea for later and start another"
            >
              Add to queue
            </Button>
            <Button
              disabled={running || !status?.run_id}
              onClick={() => act(() => api.start('', status!.run_id!))}
              title="Continue the last run from its checkpoint"
            >
              Resume last
            </Button>
            <Button disabled={!running} onClick={() => act(() => api.pause(!status?.paused))}>
              {status?.paused ? 'Resume' : 'Pause'}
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

        <QueueCard
          queue={queue}
          on={queueOn}
          running={running}
          message={queueMsg}
          onToggle={() => {
            setQueueMsg(null);
            setQueueOn(!queueOn);
          }}
          onRemove={(i) => setQueue(queue.filter((_, j) => j !== i))}
          onClear={() => setQueue([])}
        />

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

        {running && (
          <Card title="Tell Hush something">
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                const text = note.trim();
                if (!text) return;
                api
                  .note(text)
                  .then((r) => {
                    setNote('');
                    setNoteMsg(r.detail);
                  })
                  .catch((er: Error) => setNoteMsg(er.message));
              }}
            >
              <input
                className={inputCls}
                value={note}
                onChange={(e) => setNote(e.target.value)}
                placeholder="e.g. Use a dark theme, or: skip the login page"
                aria-label="Message to the agent"
                maxLength={1000}
              />
              <Button type="submit">Send</Button>
            </form>
            {noteMsg && <p className="mt-2 text-xs text-text-muted">{noteMsg}</p>}
          </Card>
        )}

        <LiveView runId={status?.run_id ?? null} events={events} running={running} hasFrame={status?.has_frame === true} />

        <ReportCard runId={status?.run_id ?? null} ready={!!status && status.state !== 'running' && status.state !== 'idle' && status.has_report === true} />
        <ProjectCard runId={status?.run_id ?? null} ready={!!status && status.state !== 'running' && status.state !== 'idle'} />
        <ArtifactsCard runId={status?.run_id ?? null} ready={!!status && status.state !== 'running' && status.state !== 'idle'} />

        <Card title="Activity">
          <EventFeed events={events} />
        </Card>
      </div>

      <aside className="min-w-0 space-y-5">
        <Card title="Status">
          <p className={`text-lg font-medium ${status?.state === 'running' ? 'text-accent' : status?.state === 'error' ? 'text-danger' : ''}`}>
            {status ? (status.paused && status.state === 'running' ? 'Paused' : STATE_TEXT[status.state]) : 'Connecting…'}
          </p>
          {status?.idea && <p className="mt-1 text-sm text-text-muted">{status.idea}</p>}
          <dl className="mt-4 grid grid-cols-2 gap-y-2 text-sm">
            <dt className="text-text-muted">Run</dt>
            <dd className="font-mono text-xs">{status?.run_id ?? '—'}</dd>
            <dt className="text-text-muted">Step</dt>
            <dd>{status?.step ?? 0}</dd>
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
