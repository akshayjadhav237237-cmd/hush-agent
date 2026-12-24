import React, { useEffect, useState } from 'react';
import { api, type UpdateCheck, type VersionInfo } from './api';
import { Button, Card, Notice } from './ui';
import { DOCS_URL, PRIVACY_URL, SECURITY_URL, TROUBLESHOOTING_URL, reportProblemUrl } from './links';

const SHORTCUTS: [string, string][] = [
  ['Ctrl + Enter', 'Start the run (while typing an idea)'],
  ['1 – 6', 'Switch tab: Setup, Run, Pipeline, History, Settings, Help'],
  ['?', 'Open this Help tab'],
  ['Esc', 'Close the tour'],
  ['Ctrl + Alt + P', 'Pause or resume the run (takeover)'],
  ['Ctrl + Alt + K', 'Emergency stop (works even when this page is hidden)'],
  ['Mouse to top-left corner', 'Failsafe stop for the desktop engine'],
];

const Step: React.FC<{ n: number; title: string; body: React.ReactNode }> = ({ n, title, body }) => (
  <li className="flex gap-4">
    <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-border font-mono text-xs">{n}</span>
    <div>
      <div className="text-sm font-medium">{title}</div>
      <div className="text-sm text-text-muted">{body}</div>
    </div>
  </li>
);

const linkCls = 'underline underline-offset-2 hover:text-accent';

export const HelpView: React.FC<{ onGo: (tab: 'setup' | 'run' | 'settings') => void; onTour: () => void }> = ({ onGo, onTour }) => {
  const [info, setInfo] = useState<VersionInfo | null>(null);
  const [update, setUpdate] = useState<UpdateCheck | null>(null);
  const [diag, setDiag] = useState<string | null>(null);
  const [note, setNote] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);
  const [busy, setBusy] = useState<'diag' | 'update' | null>(null);

  useEffect(() => {
    api.version().then(setInfo).catch(() => undefined);
  }, []);

  const copyDiagnostics = async () => {
    setBusy('diag');
    setNote(null);
    try {
      const text = JSON.stringify(await api.diagnostics(), null, 2);
      setDiag(text);
      try {
        await navigator.clipboard.writeText(text);
        setNote({ tone: 'ok', text: 'Copied. Read it before you share it: it has no keys, but it does list your settings and setup results.' });
      } catch {
        setNote({ tone: 'ok', text: 'Could not copy automatically. Select the text below and copy it.' });
      }
    } catch (e) {
      setNote({ tone: 'error', text: (e as Error).message });
    }
    setBusy(null);
  };

  const checkUpdate = async () => {
    setBusy('update');
    try {
      setUpdate(await api.checkForUpdate());
    } catch (e) {
      setUpdate({ ok: false, current: info?.version ?? '', latest: null, update_available: false, url: '', detail: (e as Error).message });
    }
    setBusy(null);
  };

  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <div className="space-y-5">
        <Card title="Quick start">
          <ol className="space-y-4">
            <Step
              n={1}
              title="Check Setup"
              body={
                <>
                  Open <button className={linkCls} onClick={() => onGo('setup')}>Setup</button>. Each check says what is missing and how to fix it. For API only mode you just need a Gemini key.
                </>
              }
            />
            <Step
              n={2}
              title="Describe what to build"
              body={
                <>
                  On <button className={linkCls} onClick={() => onGo('run')}>Run</button>, type an idea or pick a template. Press <b>Improve my idea</b> if it is rough.
                </>
              }
            />
            <Step n={3} title="Choose how to run" body="Demo to look around, API only to build with just a key, or Real to drive your desktop." />
            <Step n={4} title="Watch, steer, collect" body="Pause, send a note, or stop whenever you like. When it finishes, open or download the project from the results card." />
          </ol>
          <div className="mt-5">
            <Button onClick={onTour}>Take the tour again</Button>
          </div>
        </Card>

        <Card title="Keyboard shortcuts">
          <dl className="space-y-2 text-sm">
            {SHORTCUTS.map(([k, v]) => (
              <div key={k} className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border-subtle pb-2 last:border-0">
                <dt>
                  <kbd className="rounded-md border border-border bg-surface-2 px-2 py-0.5 font-mono text-xs">{k}</kbd>
                </dt>
                <dd className="text-text-muted">{v}</dd>
              </div>
            ))}
          </dl>
        </Card>

        <Card title="Learn more">
          <ul className="space-y-2 text-sm">
            <li><a className={linkCls} href={DOCS_URL}>Guides and tutorials</a></li>
            <li><a className={linkCls} href={TROUBLESHOOTING_URL}>Troubleshooting</a></li>
            <li><a className={linkCls} href={SECURITY_URL}>How Hush keeps you safe</a></li>
            <li><a className={linkCls} href={PRIVACY_URL}>Privacy: what leaves your computer</a></li>
          </ul>
        </Card>
      </div>

      <div className="space-y-5">
        <Card title="Version">
          <p className="text-sm">
            Hush <span className="font-mono">{info ? `v${info.version}` : '…'}</span>
            {info && <span className="text-text-muted"> · Python {info.python}</span>}
          </p>
          <p className="mt-2 text-xs text-text-muted">
            Hush never checks for updates by itself. This button asks GitHub for the newest release name, nothing else.
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <Button disabled={busy === 'update'} onClick={checkUpdate}>
              {busy === 'update' ? 'Checking…' : 'Check for updates'}
            </Button>
            {update && (
              <span className={`text-sm ${update.ok ? '' : 'text-danger'}`} role="status">
                {update.detail}{' '}
                {update.update_available && (
                  <a className={linkCls} href={update.url} target="_blank" rel="noopener noreferrer">
                    See what is new
                  </a>
                )}
              </span>
            )}
          </div>
        </Card>

        <Card title="Report a problem">
          <p className="text-sm text-text-muted">
            Press <b>Copy diagnostics</b>, then open a GitHub issue and paste it in. The bundle holds versions, your settings and the result of each setup check. It never holds API keys, your idea text or file contents.
          </p>
          <div className="mt-3 flex flex-wrap gap-3">
            <Button disabled={busy === 'diag'} onClick={copyDiagnostics}>
              {busy === 'diag' ? 'Collecting…' : 'Copy diagnostics'}
            </Button>
            <a
              className="rounded-full border border-border-strong bg-[var(--ghost-bg)] px-4 py-2 text-sm font-medium text-text transition hover:bg-[var(--ghost-hover)]"
              href={reportProblemUrl(info?.version ?? '')}
              target="_blank"
              rel="noopener noreferrer"
            >
              Open a bug report
            </a>
          </div>
          {note && <div className="mt-3"><Notice tone={note.tone}>{note.text}</Notice></div>}
          {diag && (
            <textarea
              readOnly
              aria-label="Diagnostics"
              className="mt-3 h-64 w-full rounded-2xl border border-border bg-bg p-3 font-mono text-xs text-text-muted"
              value={diag}
              onFocus={(e) => e.currentTarget.select()}
            />
          )}
        </Card>
      </div>
    </div>
  );
};
