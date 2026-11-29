import React, { useState } from 'react';
import { useStatus } from './hooks';
import { RunView } from './RunView';
import { PipelineView } from './PipelineView';
import { SettingsView } from './SettingsView';
import { HistoryView } from './HistoryView';

const TABS = [
  { id: 'run', label: 'Run' },
  { id: 'pipeline', label: 'Pipeline' },
  { id: 'history', label: 'History' },
  { id: 'settings', label: 'Settings' },
] as const;
type Tab = (typeof TABS)[number]['id'];

export const ControlApp: React.FC = () => {
  const [tab, setTab] = useState<Tab>('run');
  const { status, error, refresh } = useStatus();
  const running = status?.state === 'running';
  const needsYou = Boolean(status?.question);

  return (
    <div className="min-h-screen bg-bg text-text">
      <header className="border-b border-border-subtle">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-4 px-4 py-3">
          <span className="text-lg font-semibold">🤫 Hush</span>
          <nav className="flex gap-1" aria-label="Sections">
            {TABS.map((t) => (
              <button
                key={t.id}
                onClick={() => setTab(t.id)}
                aria-current={tab === t.id ? 'page' : undefined}
                className={`relative rounded-lg px-3 py-1.5 text-sm ${tab === t.id ? 'bg-surface-2 text-text' : 'text-text-muted hover:text-text'}`}
              >
                {t.label}
                {t.id === 'run' && needsYou && <span className="absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full bg-warning" aria-label="needs attention" />}
              </button>
            ))}
          </nav>
          <span className="ml-auto flex items-center gap-2 text-xs text-text-muted">
            <span className={`h-2 w-2 rounded-full ${error ? 'bg-danger' : running ? 'bg-accent animate-pulse' : 'bg-grey'}`} />
            {error ? 'Server unreachable' : running ? 'Running' : 'Idle'}
          </span>
        </div>
      </header>
      <main className="mx-auto max-w-6xl px-4 py-6">
        {error && (
          <p role="alert" className="mb-4 rounded-xl border border-danger/40 p-3 text-sm text-danger">
            Can't reach the Hush control server. Start it with <code className="font-mono">python -m server.app</code> from the <code className="font-mono">agent/</code> folder.
          </p>
        )}
        {tab === 'run' && <RunView status={status} refresh={refresh} />}
        {tab === 'pipeline' && <PipelineView locked={running} />}
        {tab === 'history' && <HistoryView running={running} onResumed={() => { refresh(); setTab('run'); }} />}
        {tab === 'settings' && <SettingsView locked={running} />}
      </main>
    </div>
  );
};
