import React, { Suspense, lazy, useEffect, useState } from 'react';
import { useStatus } from './hooks';
import { RunView } from './RunView';
import { useAttention } from './attention';
import { api, UNAUTHORIZED_EVENT, type AuthStatus, type Readiness } from './api';
import { PageHead } from './ui';
import { mockActive } from './mock';
import { LoginGate } from './LoginGate';
import { Welcome, hasSeenWelcome, markWelcomeSeen } from './Welcome';
import { DOCS_URL, PRIVACY_URL, SECURITY_URL, SITE_URL, reportProblemUrl } from './links';
import { useTheme } from './theme';
import { resolveStatus, type StatusTone } from './statusModel';
import { ArrowUpRight, Moon, Sun } from 'lucide-react';

// The Run tab is what people see first, so it ships with the page. The other tabs load the first time they are opened.
const SetupView = lazy(() => import('./SetupView').then((m) => ({ default: m.SetupView })));
const PipelineView = lazy(() => import('./PipelineView').then((m) => ({ default: m.PipelineView })));
const HistoryView = lazy(() => import('./HistoryView').then((m) => ({ default: m.HistoryView })));
const SettingsView = lazy(() => import('./SettingsView').then((m) => ({ default: m.SettingsView })));
const HelpView = lazy(() => import('./HelpView').then((m) => ({ default: m.HelpView })));

const TABS = [
  { id: 'setup', label: 'Setup', eyebrow: 'SETUP', plain: 'Get ', italic: 'ready.', sub: 'Check that everything Hush needs is in place, and fix what is missing without touching a terminal.' },
  { id: 'run', label: 'Run', eyebrow: 'RUN', plain: 'Build it ', italic: 'quietly.', sub: 'Describe what to build, then watch Hush work. It only interrupts you when a human decision is needed.' },
  { id: 'pipeline', label: 'Pipeline', eyebrow: 'PIPELINE', plain: 'Set the ', italic: 'order.', sub: 'Reorder, switch off or rewrite the stages Hush follows. Safety and escalation rules are always added and cannot be removed.' },
  { id: 'history', label: 'History', eyebrow: 'HISTORY', plain: 'Every run, ', italic: 'on record.', sub: 'See how your runs are going, review what happened, verify the tamper-evident audit chain, or pick a run back up where it stopped.' },
  { id: 'settings', label: 'Settings', eyebrow: 'SETTINGS', plain: 'Your ', italic: 'rules.', sub: 'Choose the mode, model and limits, and keep your API keys in memory only.' },
  { id: 'help', label: 'Help', eyebrow: 'HELP', plain: 'Find your ', italic: 'way.', sub: 'A quick start, keyboard shortcuts, the version you are on, and a safe way to report a problem.' },
] as const;
type Tab = (typeof TABS)[number]['id'];

const pillDot: Record<StatusTone, string> = {
  neutral: 'bg-grey',
  accent: 'bg-accent',
  warning: 'bg-warning',
  danger: 'bg-danger',
};

const Loading: React.FC = () => (
  <p role="status" className="py-10 text-center text-sm text-text-muted">
    Loading…
  </p>
);

/** Browsers driven by automation (tests, Lighthouse) should not meet a first-visit dialog. */
const automated = (): boolean => typeof navigator !== 'undefined' && navigator.webdriver === true;

const Shell: React.FC<{ canSignOut: boolean; onSignedOut: () => void }> = ({ canSignOut, onSignedOut }) => {
  const [tab, setTab] = useState<Tab>('run');
  const [setup, setSetup] = useState<Readiness | null>(null);
  const [version, setVersion] = useState<string>('');
  const [tour, setTour] = useState<boolean>(() => !hasSeenWelcome() && !automated());
  const { status, error, refresh } = useStatus();
  const { theme, toggleTheme } = useTheme();

  // On first load, find out whether setup is finished and send a new user to the Setup tab.
  useEffect(() => {
    api
      .readiness()
      .then((r) => {
        setSetup(r);
        if (!r.ready && !mockActive) setTab('setup');
      })
      .catch(() => undefined);
    api.version().then((v) => setVersion(v.version)).catch(() => undefined);
  }, []);

  // Re-check when you come back to a tab, so the setup warning reflects the run mode you just picked.
  useEffect(() => {
    api.readiness().then(setSetup).catch(() => undefined);
  }, [tab]);

  // Keyboard shortcuts: 1-6 switch tabs, ? opens Help, Ctrl+Alt+P toggles pause/takeover while running.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (tour) return;

      if (e.ctrlKey && e.altKey && e.key.toLowerCase() === 'p') {
        if (status?.state === 'running') {
          e.preventDefault();
          api.pause(!status.paused).then(refresh).catch(() => undefined);
        }
        return;
      }

      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const el = e.target as HTMLElement | null;
      if (el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || el.isContentEditable)) return;
      const n = Number(e.key);
      if (Number.isInteger(n) && n >= 1 && n <= TABS.length) {
        setTab(TABS[n - 1].id);
      } else if (e.key === '?') {
        setTab('help');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [tour, status, refresh]);

  const closeTour = (go?: 'setup' | 'run') => {
    markWelcomeSeen();
    setTour(false);
    if (go) setTab(go);
  };

  const running = status?.state === 'running';
  const alerts = useAttention(status);
  const needsYou = Boolean(status?.question);
  const current = TABS.find((t) => t.id === tab)!;
  const offline = Boolean(error) && !mockActive;
  const resolved = resolveStatus(status, offline);

  return (
    <div className="relative min-h-screen bg-bg text-text">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50 focus:rounded-full focus:bg-text focus:px-4 focus:py-2 focus:text-bg"
      >
        Skip to content
      </a>

      <nav
        aria-label="Sections"
        className="sticky top-0 z-40 mx-auto flex w-fit max-w-full items-center gap-1 overflow-x-auto rounded-b-[22px] border-x border-b border-border bg-[var(--nav-bg)] px-2 py-2 shadow-lg sm:gap-3 sm:px-6"
      >
        <button
          type="button"
          onClick={() => {
            setTab('run');
            window.scrollTo({ top: 0, behavior: 'smooth' });
          }}
          aria-label="Hush panel home"
          className="mr-0.5 flex min-h-11 min-w-11 shrink-0 cursor-pointer items-center justify-center gap-1 font-display text-xs font-extrabold tracking-tight text-text sm:mr-2 sm:min-h-0 sm:min-w-0 sm:gap-1.5 sm:text-sm"
        >
          HUSH
          <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
        </button>

        <div className="flex shrink-0 items-center gap-0 sm:gap-1.5">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id)}
              aria-current={tab === t.id ? 'page' : undefined}
              className={`relative min-h-11 shrink-0 rounded-full px-1.5 py-1.5 text-[11px] transition-colors sm:min-h-0 sm:px-3 sm:py-1 sm:text-sm ${
                tab === t.id
                  ? 'font-medium text-[var(--nav-active)]'
                  : 'text-[var(--nav-text)] hover:text-[var(--nav-active)]'
              }`}
            >
              {t.label}
              {tab === t.id && (
                <span className="absolute -bottom-0.5 left-1/2 h-1 w-1 -translate-x-1/2 rounded-full bg-accent" aria-hidden="true" />
              )}
              {t.id === 'setup' && setup && !setup.ready && (
                <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-danger" aria-label="setup incomplete" />
              )}
              {t.id === 'run' && needsYou && (
                <span className="absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full bg-warning" aria-label="needs attention" />
              )}
            </button>
          ))}
        </div>

        <button
          type="button"
          onClick={toggleTheme}
          aria-label={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
          className="ml-1 flex h-9 w-9 shrink-0 items-center justify-center rounded-full border border-border text-[var(--nav-text)] transition hover:border-border-strong hover:text-text"
        >
          {theme === 'dark' ? <Sun className="h-4 w-4" aria-hidden="true" /> : <Moon className="h-4 w-4" aria-hidden="true" />}
        </button>
      </nav>

      <main id="main" tabIndex={-1} className="mx-auto max-w-[1280px] px-4 pb-20 pt-10 outline-none sm:px-6 sm:pt-14 lg:px-8">
        {mockActive && (
          <p className="mb-8 rounded-2xl border border-border bg-surface px-4 py-3 text-sm text-text-muted">
            <span className="section-label mr-2">[ DEMO ]</span>
            Simulated data is active. Nothing here runs a real agent. Start a run to try the timeline, answer panel, and budget meter.
          </p>
        )}
        {offline && (
          <p role="alert" className="mb-8 rounded-2xl border border-danger/40 px-4 py-3 text-sm text-danger">
            Can't reach the Hush control server. Start it with <code className="font-mono">python -m server.app</code> from the{' '}
            <code className="font-mono">agent/</code> folder.
          </p>
        )}

        <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
          <PageHead eyebrow={current.eyebrow} plain={current.plain} italic={current.italic} sub={current.sub} />
          <div className="mb-8 flex flex-wrap items-center gap-4 sm:mb-10">
            <span className="flex items-center gap-2 font-mono text-xs uppercase tracking-widest text-text-muted">
              <span
                className={`h-2 w-2 rounded-full ${pillDot[resolved.tone]} ${resolved.pulse ? 'animate-pulse' : ''}`}
                aria-hidden="true"
              />
              {resolved.label}
            </span>
            {alerts.permission === 'default' && (
              <button
                type="button"
                onClick={alerts.enable}
                className="inline-flex min-h-11 items-center text-sm text-text/75 underline underline-offset-2 transition-colors hover:text-accent sm:min-h-0"
              >
                Alert me when Hush needs me
              </button>
            )}
            <a
              href={SITE_URL}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex min-h-11 items-center gap-1 text-sm text-text/75 transition-colors hover:text-accent sm:min-h-0"
            >
              Back to site <ArrowUpRight className="h-3.5 w-3.5 opacity-60" aria-hidden="true" />
            </a>
          </div>
        </div>

        {tab === 'run' && setup && !setup.ready && !mockActive && (
          <p className="mb-6 rounded-2xl border border-warning/40 px-4 py-3 text-sm">
            Setup is not finished ({setup.missing.join(', ')}).{' '}
            <button type="button" className="underline underline-offset-2 hover:text-accent" onClick={() => setTab('setup')}>
              Open Setup
            </button>
          </p>
        )}
        {tab === 'run' && <RunView status={status} offline={offline} refresh={refresh} />}
        <Suspense fallback={<Loading />}>
          {tab === 'setup' && <SetupView onChange={setSetup} />}
          {tab === 'pipeline' && <PipelineView locked={running} />}
          {tab === 'history' && (
            <HistoryView
              running={running}
              onResumed={() => {
                refresh();
                setTab('run');
              }}
            />
          )}
          {tab === 'settings' && <SettingsView locked={running} />}
          {tab === 'help' && <HelpView onGo={setTab} onTour={() => setTour(true)} />}
        </Suspense>
      </main>

      <footer className="border-t border-border-subtle px-4 py-8 text-xs text-text-muted sm:px-6 lg:px-8">
        <div className="mx-auto flex max-w-[1280px] flex-wrap items-center justify-between gap-3">
          <span className="font-mono">Hush{version ? ` v${version}` : ''}</span>
          <nav aria-label="Footer" className="flex flex-wrap items-center gap-x-3 gap-y-1 sm:gap-x-5 sm:gap-y-2">
            <a className="inline-flex min-h-11 min-w-11 items-center hover:text-accent sm:min-h-0 sm:min-w-0" href={DOCS_URL}>
              Docs
            </a>
            <a className="inline-flex min-h-11 min-w-11 items-center hover:text-accent sm:min-h-0 sm:min-w-0" href={SECURITY_URL}>
              Security
            </a>
            <a className="inline-flex min-h-11 min-w-11 items-center hover:text-accent sm:min-h-0 sm:min-w-0" href={PRIVACY_URL}>
              Privacy
            </a>
            <a
              className="inline-flex min-h-11 items-center hover:text-accent sm:min-h-0"
              href={reportProblemUrl(version)}
              target="_blank"
              rel="noopener noreferrer"
            >
              Report a problem
            </a>
            {canSignOut && (
              <button
                type="button"
                className="underline underline-offset-2 hover:text-accent"
                onClick={() => {
                  api.logout().catch(() => undefined).finally(onSignedOut);
                }}
              >
                Sign out
              </button>
            )}
          </nav>
        </div>
      </footer>

      {tour && <Welcome onClose={closeTour} />}
    </div>
  );
};

/** Decides between the sign-in screen and the dashboard. The dashboard only starts talking to the server once you are in. */
export const ControlApp: React.FC = () => {
  const [auth, setAuth] = useState<AuthStatus | null>(null);

  useEffect(() => {
    // If the server cannot be reached at all, show the dashboard anyway: it explains how to start the server.
    api.authStatus().then(setAuth).catch(() => setAuth({ required: false, authenticated: true }));
    const onUnauthorized = () => setAuth({ required: true, authenticated: false });
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  if (auth === null) return <div className="min-h-screen bg-bg" aria-busy="true" />;
  if (auth.required && !auth.authenticated) return <LoginGate onSignedIn={() => setAuth({ required: true, authenticated: true })} />;
  return <Shell canSignOut={auth.required} onSignedOut={() => setAuth({ required: true, authenticated: false })} />;
};
