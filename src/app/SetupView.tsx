import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, Check, CheckCircle2, Copy, XCircle } from 'lucide-react';
import { api, type Readiness, type ReadinessCheck } from './api';
import { Button, Card, Eyebrow, Notice } from './ui';

const ICON: Record<ReadinessCheck['status'], React.ReactNode> = {
  pass: <CheckCircle2 className="h-5 w-5 text-accent" aria-label="Ready" />,
  warn: <AlertTriangle className="h-5 w-5 text-warning" aria-label="Needs review" />,
  fail: <XCircle className="h-5 w-5 text-danger" aria-label="Missing" />,
};

const CopyCommand: React.FC<{ command: string }> = ({ command }) => {
  const [state, setState] = useState<'idle' | 'copied' | 'error'>('idle');

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(command);
      setState('copied');
      window.setTimeout(() => setState('idle'), 1800);
    } catch {
      setState('error');
      window.setTimeout(() => setState('idle'), 2200);
    }
  };

  return (
    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-border bg-bg px-3.5 py-2">
      <code className="break-all font-mono text-xs text-text">{command}</code>
      <button
        type="button"
        onClick={copy}
        className="inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-full border border-border bg-surface-2 px-3 py-1 text-xs font-medium text-text transition hover:border-accent sm:min-h-0"
        aria-label={`Copy command ${command}`}
      >
        {state === 'copied' ? (
          <>
            <Check className="h-3.5 w-3.5 text-accent" aria-hidden="true" />
            Copied
          </>
        ) : state === 'error' ? (
          'Copy failed'
        ) : (
          <>
            <Copy className="h-3.5 w-3.5 text-text-muted" aria-hidden="true" />
            Copy
          </>
        )}
      </button>
    </div>
  );
};

const CheckItem: React.FC<{
  check: ReadinessCheck;
  busy: boolean;
  note?: { tone: 'ok' | 'error'; text: string };
  onAct: (c: ReadinessCheck) => void;
}> = ({ check: c, busy, note, onAct }) => {
  const showGuidance = c.status !== 'pass' && (c.why || c.fix || c.command);

  return (
    <li className="rounded-[28px] border border-border bg-surface p-5">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 shrink-0">{ICON[c.status]}</span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-text">{c.title}</span>
            {!c.required && <span className="section-label">[ optional ]</span>}
          </div>
          {c.detail && <p className="mt-1 break-words text-sm text-text-muted">{c.detail}</p>}
          {showGuidance && (
            <div className="mt-3 space-y-2 rounded-2xl border border-border bg-surface-2 p-3.5 text-sm">
              {c.why && (
                <p className="text-text-muted">
                  <span className="font-medium text-text">Why it matters:</span> {c.why}
                </p>
              )}
              {c.fix && (
                <p className="text-text-muted">
                  <span className="font-medium text-text">Fix:</span> {c.fix}
                </p>
              )}
              {c.command && <CopyCommand command={c.command} />}
            </div>
          )}
          {c.action && (
            <div className="mt-3">
              <Button disabled={busy} onClick={() => onAct(c)}>
                {busy
                  ? 'Working…'
                  : c.action === 'login'
                    ? c.status === 'pass'
                      ? 'Sign in again'
                      : 'Open sign-in window'
                    : 'Test the model'}
              </Button>
            </div>
          )}
          {note && (
            <div className="mt-3">
              <Notice tone={note.tone}>{note.text}</Notice>
            </div>
          )}
        </div>
      </div>
    </li>
  );
};

export const SetupView: React.FC<{ onChange?: (r: Readiness) => void }> = ({ onChange }) => {
  const [data, setData] = useState<Readiness | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<string, { tone: 'ok' | 'error'; text: string }>>({});

  const load = useCallback(() => {
    setLoading(true);
    api
      .readiness()
      .then((r) => {
        setData(r);
        onChange?.(r);
        setNotes((n) => {
          if (!n._page) return n;
          const next = { ...n };
          delete next._page;
          return next;
        });
      })
      .catch((e: Error) => setNotes((n) => ({ ...n, _page: { tone: 'error', text: e.message || 'Could not load setup checks.' } })))
      .finally(() => setLoading(false));
  }, [onChange]);

  useEffect(() => {
    load();
  }, [load]);

  const note = (id: string, tone: 'ok' | 'error', text: string) => setNotes((n) => ({ ...n, [id]: { tone, text } }));

  const act = async (c: ReadinessCheck) => {
    setBusy(c.id);
    try {
      if (c.action === 'test_model') {
        const r = await api.testModel();
        note(c.id, r.ok ? 'ok' : 'error', r.ok ? `The model answered (${r.model ?? 'ok'}).` : `${r.detail} ${r.hint}`.trim());
      } else if (c.action === 'login') {
        const r = await api.startLogin();
        note(c.id, 'ok', `${r.detail} When you finish, press Check again.`);
      }
    } catch (e) {
      note(c.id, 'error', (e as Error).message || 'Action failed.');
    }
    setBusy(null);
  };

  if (!data) {
    return (
      <div className="mx-auto max-w-3xl">
        {notes._page ? (
          <Notice tone="error">{notes._page.text}</Notice>
        ) : (
          <p role="status" className="text-sm text-text-muted">
            Checking your setup…
          </p>
        )}
      </div>
    );
  }

  const pct = data.total ? Math.round((data.passed / data.total) * 100) : 0;
  const requiredChecks = data.checks.filter((c) => c.required);
  const optionalChecks = data.checks.filter((c) => !c.required);

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <Card
        title="First-run checklist"
        right={
          <Button disabled={loading} onClick={load}>
            {loading ? 'Checking…' : 'Check again'}
          </Button>
        }
      >
        <p className="text-lg font-medium text-text">
          {data.ready
            ? 'Ready to run Hush.'
            : `${data.passed} of ${data.total} required checks passing`}
        </p>
        <div
          className="mt-3 h-1.5 overflow-hidden rounded-full bg-surface-2"
          role="progressbar"
          aria-valuenow={pct}
          aria-valuemin={0}
          aria-valuemax={100}
        >
          <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${pct}%` }} />
        </div>
        {!data.ready && (
          <p className="mt-3 text-sm text-text-muted">
            Still needed: {data.missing.join(', ')}.
          </p>
        )}
        {notes._page && (
          <div className="mt-3">
            <Notice tone={notes._page.tone}>{notes._page.text}</Notice>
          </div>
        )}
      </Card>

      {data.checks.length === 0 && (
        <Notice tone="error">No setup checks returned from the server. Restart the server and try again.</Notice>
      )}

      {requiredChecks.length > 0 && (
        <section aria-label="Required checks" className="space-y-3">
          <Eyebrow label="Required" />
          <ul className="space-y-3">
            {requiredChecks.map((c) => (
              <CheckItem key={c.id} check={c} busy={busy === c.id} note={notes[c.id]} onAct={act} />
            ))}
          </ul>
        </section>
      )}

      {optionalChecks.length > 0 && (
        <section aria-label="Optional checks" className="space-y-3">
          <Eyebrow label="Optional" />
          <ul className="space-y-3">
            {optionalChecks.map((c) => (
              <CheckItem key={c.id} check={c} busy={busy === c.id} note={notes[c.id]} onAct={act} />
            ))}
          </ul>
        </section>
      )}
    </div>
  );
};

