import React, { useEffect, useState } from 'react';
import { useStatus } from './hooks';
import { RunView } from './RunView';
import { PipelineView } from './PipelineView';
import { SettingsView } from './SettingsView';
import { HistoryView } from './HistoryView';
import { SetupView } from './SetupView';
import { useAttention } from './attention';
import { api, type Readiness } from './api';
import { PageHead } from './ui';
import { mockActive } from './mock';
import { ArrowUpRight } from 'lucide-react';

const CANONICAL_URL = 'https://akshayjadhav237237-cmd.github.io/hush-agent/';

const TABS = [
  { id: 'setup', label: 'Setup', eyebrow: 'SETUP', plain: 'Get ', italic: 'ready.', sub: 'Check that everything Hush needs is in place, and fix what is missing without touching a terminal.' },
  { id: 'run', label: 'Run', eyebrow: 'RUN', plain: 'Build it ', italic: 'quietly.', sub: 'Describe what to build, then watch Hush work. It only interrupts you when a human decision is needed.' },
  { id: 'pipeline', label: 'Pipeline', eyebrow: 'PIPELINE', plain: 'Set the ', italic: 'order.', sub: 'Reorder, switch off or rewrite the stages Hush follows. Safety and escalation rules are always added and cannot be removed.' },
  { id: 'history', label: 'History', eyebrow: 'HISTORY', plain: 'Every run, ', italic: 'on record.', sub: 'Review what happened, verify the tamper-evident audit chain, or pick a run back up where it stopped.' },
  { id: 'settings', label: 'Settings', eyebrow: 'SETTINGS', plain: 'Your ', italic: 'rules.', sub: 'Choose the mode, model and limits, and keep your API keys in memory only.' },
] as const;
type Tab = (typeof TABS)[number]['id'];

export const ControlApp: React.FC = () => {
  const [tab, setTab] = useState<Tab>('run');
  const [setup, setSetup] = useState<Readiness | null>(null);
  const { status, error, refresh } = useStatus();

  // On first load, find out whether setup is finished and send a new user to the Setup tab.
  useEffect(() => {
    api
      .readiness()
      .then((r) => {
        setSetup(r);
        if (!r.ready && !mockActive) setTab('setup');
      })
      .catch(() => undefined);
  }, []);

  // Re-check when you come back to a tab, so the setup warning reflects the run mode you just picked.
  useEffect(() => {
    api.readiness().then(setSetup).catch(() => undefined);
  }, [tab]);
  const running = status?.state === 'running';
  const alerts = useAttention(status);
  const needsYou = Boolean(status?.question);
  const current = TABS.find((t) => t.id === tab)!;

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
              {t.id === 'setup' && setup && !setup.ready && <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-danger" aria-label="setup incomplete" />}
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

        <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
          <PageHead eyebrow={current.eyebrow} plain={current.plain} italic={current.italic} sub={current.sub} />
          <div className="mb-8 flex items-center gap-4 sm:mb-10">
            <span className="flex items-center gap-2 font-mono text-xs uppercase tracking-widest text-text-muted">
              <span className={`h-2 w-2 rounded-full ${error && !mockActive ? 'bg-danger' : running ? 'animate-pulse bg-accent' : 'bg-grey'}`} />
              {error && !mockActive ? 'Offline' : running ? 'Running' : 'Idle'}
            </span>
            {alerts.permission === 'default' && (
              <button onClick={alerts.enable} className="text-sm text-text/75 underline underline-offset-2 transition-colors hover:text-accent">
                Alert me when Hush needs me
              </button>
            )}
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

        {tab === 'run' && setup && !setup.ready && !mockActive && (
          <p className="mb-6 rounded-2xl border border-warning/40 px-4 py-3 text-sm">
            Setup is not finished ({setup.missing.join(', ')}).{' '}
            <button className="underline underline-offset-2 hover:text-accent" onClick={() => setTab('setup')}>
              Open Setup
            </button>
          </p>
        )}
        {tab === 'setup' && <SetupView onChange={setSetup} />}
        {tab === 'run' && <RunView status={status} refresh={refresh} />}
        {tab === 'pipeline' && <PipelineView locked={running} />}
        {tab === 'history' && <HistoryView running={running} onResumed={() => { refresh(); setTab('run'); }} />}
        {tab === 'settings' && <SettingsView locked={running} />}
      </main>
    </div>
  );
};
