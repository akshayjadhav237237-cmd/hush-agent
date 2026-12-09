import React, { useEffect, useState } from 'react';
import { api, type HealthCheckItem, type HealthSummary } from './api';
import { useStatus } from './hooks';
import { RunView } from './RunView';
import { PipelineView } from './PipelineView';
import { SettingsView } from './SettingsView';
import { HistoryView } from './HistoryView';
import { PageHead } from './ui';
import { mockActive } from './mock';
import { ArrowUpRight } from 'lucide-react';

const HEALTH_BADGE: Record<HealthCheckItem['status'], string> = {
  PASS: 'border-accent/40 bg-accent/10 text-accent',
  WARN: 'border-warning/40 bg-warning/10 text-warning',
  FAIL: 'border-danger/40 bg-danger/10 text-danger',
  UNKNOWN: 'border-border bg-surface-2 text-text-muted',
};

const CANONICAL_URL = 'https://akshayjadhav237237-cmd.github.io/hush-agent/';

const TABS = [
  { id: 'run', label: 'Run', eyebrow: 'RUN', plain: 'Build it ', italic: 'quietly.', sub: 'Describe what to build, then watch Hush work. It only interrupts you when a human decision is needed.' },
  { id: 'pipeline', label: 'Pipeline', eyebrow: 'PIPELINE', plain: 'Set the ', italic: 'order.', sub: 'Reorder, switch off or rewrite the stages Hush follows. Safety and escalation rules are always added and cannot be removed.' },
  { id: 'history', label: 'History', eyebrow: 'HISTORY', plain: 'Every run, ', italic: 'on record.', sub: 'Review what happened, verify the tamper-evident audit chain, or pick a run back up where it stopped.' },
  { id: 'settings', label: 'Settings', eyebrow: 'SETTINGS', plain: 'Your ', italic: 'rules.', sub: 'Choose the mode, model and limits, and keep your API keys in memory only.' },
] as const;
type Tab = (typeof TABS)[number]['id'];

export const ControlApp: React.FC = () => {
  const [tab, setTab] = useState<Tab>('run');
  const { status, error, refresh } = useStatus();
  const [health, setHealth] = useState<HealthSummary | null>(null);
  const running = status?.state === 'running';
  const needsYou = Boolean(status?.question);
  const current = TABS.find((t) => t.id === tab)!;

  useEffect(() => {
    let stop = false;
    const loadHealth = () => {
      api
        .health()
        .then((h) => {
          if (!stop) setHealth(h);
        })
        .catch(() => undefined);
    };
    loadHealth();
    const t = setInterval(loadHealth, 10000);
    return () => {
      stop = true;
      clearInterval(t);
    };
  }, []);

  return (
    <div className="relative min-h-screen bg-bg text-text">
      {/* Black tab hanging from the top edge, like the landing page nav */}
      <nav
        aria-label="Sections"
        className="sticky top-0 z-40 mx-auto flex w-fit max-w-full items-center gap-1 rounded-b-[22px] border-x border-b border-white/10 bg-black px-3 py-2 shadow-2xl sm:gap-3 sm:px-8"
      >
        <button
          type="button"
          onClick={() => {
            setTab('run');
            window.scrollTo({ top: 0, behavior: 'smooth' });
          }}
          aria-label="Hush panel home"
          className="mr-1 flex cursor-pointer items-center gap-1.5 font-display text-sm font-extrabold tracking-tight text-text sm:mr-3"
        >
          HUSH
          <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
        </button>
        <div className="flex items-center gap-0.5 sm:gap-2">
          {TABS.map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              aria-current={tab === t.id ? 'page' : undefined}
              className={`relative rounded-full px-2.5 py-1 text-xs transition-colors sm:px-3 sm:text-sm ${tab === t.id ? 'font-medium text-white' : 'text-[#cfcfc8] hover:text-white'}`}
            >
              {t.label}
              {tab === t.id && <span className="absolute -bottom-0.5 left-1/2 h-1 w-1 -translate-x-1/2 rounded-full bg-accent" aria-hidden="true" />}
              {t.id === 'run' && needsYou && <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-warning" aria-label="needs attention" />}
            </button>
          ))}
        </div>
      </nav>

      <main className="mx-auto max-w-[1280px] px-4 pb-20 pt-10 sm:px-6 sm:pt-14 lg:px-8">
        {mockActive && (
          <p className="mb-8 rounded-2xl border border-border bg-surface px-4 py-3 text-sm text-text-muted">
            <span className="section-label mr-2">[ DEMO ]</span>
            You are looking at the control panel with simulated data. Nothing here runs a real agent. Start a run and answer the prompt that appears, or reorder the pipeline.
          </p>
        )}
        {error && !mockActive && (
          <p role="alert" className="mb-8 rounded-2xl border border-danger/40 px-4 py-3 text-sm text-danger">
            Can't reach the Hush control server. Start it with <code className="font-mono">python -m server.app</code> from the <code className="font-mono">agent/</code> folder.
          </p>
        )}

        <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
          <PageHead eyebrow={current.eyebrow} plain={current.plain} italic={current.italic} sub={current.sub} />
          <div className="mb-8 flex items-center gap-4 sm:mb-10">
            <span className="flex items-center gap-2 font-mono text-xs uppercase tracking-widest text-text-muted">
              <span className={`h-2 w-2 rounded-full ${error && !mockActive ? 'bg-danger' : running ? 'animate-pulse bg-accent' : 'bg-grey'}`} />
              {error && !mockActive ? 'Offline' : running ? 'Running' : 'Idle'}
            </span>
            <a
              href={CANONICAL_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-sm text-text/75 transition-colors hover:text-accent"
            >
              Back to site <ArrowUpRight className="h-3.5 w-3.5 opacity-60" aria-hidden="true" />
            </a>
          </div>
        </div>

        {health && (
          <section
            aria-label="Desktop health strip"
            className="mb-6 flex flex-wrap items-center gap-2 rounded-2xl border border-border bg-surface px-4 py-2.5 text-xs"
          >
            <span className="font-mono uppercase tracking-wider text-text-muted">Health</span>
            {health.checks.map((c) => (
              <span
                key={c.label}
                title={c.detail}
                className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[11px] ${HEALTH_BADGE[c.status]}`}
              >
                <span>{c.label}:</span>
                <span className="font-semibold">{c.status}</span>
              </span>
            ))}
          </section>
        )}

        {tab === 'run' && <RunView status={status} refresh={refresh} />}
        {tab === 'pipeline' && <PipelineView locked={running} />}
        {tab === 'history' && <HistoryView running={running} onResumed={() => { refresh(); setTab('run'); }} />}
        {tab === 'settings' && <SettingsView locked={running} />}
      </main>
    </div>
  );
};
