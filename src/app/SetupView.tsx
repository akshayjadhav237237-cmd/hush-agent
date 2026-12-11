import React, { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, XCircle } from 'lucide-react';
import { api, type Readiness, type ReadinessCheck } from './api';
import { Button, Card, Notice } from './ui';

const ICON: Record<ReadinessCheck['status'], React.ReactNode> = {
  pass: <CheckCircle2 className="h-5 w-5 text-accent" aria-label="Ready" />,
  warn: <AlertTriangle className="h-5 w-5 text-warning" aria-label="Needs a look" />,
  fail: <XCircle className="h-5 w-5 text-danger" aria-label="Missing" />,
};

export const SetupView: React.FC<{ onChange?: (r: Readiness) => void }> = ({ onChange }) => {
  const [data, setData] = useState<Readiness | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [notes, setNotes] = useState<Record<string, { tone: 'ok' | 'error'; text: string }>>({});

  const load = useCallback(() => {
    api
      .readiness()
      .then((r) => {
        setData(r);
        onChange?.(r);
      })
      .catch((e: Error) => setNotes((n) => ({ ...n, _page: { tone: 'error', text: e.message } })));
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
        note(c.id, 'ok', `${r.detail} When you are done, press Check again.`);
      }
    } catch (e) {
      note(c.id, 'error', (e as Error).message);
    }
    setBusy(null);
  };

  if (!data) return <p className="text-text-muted">{notes._page ? notes._page.text : 'Checking your setup…'}</p>;

  const pct = data.total ? Math.round((data.passed / data.total) * 100) : 0;
  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <Card
        title="Readiness"
        right={<Button onClick={load}>Check again</Button>}
      >
        <p className="text-lg font-medium">
          {data.ready ? 'You are ready to run Hush.' : `${data.passed} of ${data.total} things ready`}
        </p>
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-surface-2" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
          <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${pct}%` }} />
        </div>
        {!data.ready && <p className="mt-3 text-sm text-text-muted">Still needed: {data.missing.join(', ')}.</p>}
      </Card>

      <ul className="space-y-3">
        {data.checks.map((c) => (
          <li key={c.id} className="rounded-[28px] border border-border bg-surface p-5">
            <div className="flex items-start gap-3">
              <span className="mt-0.5 shrink-0">{ICON[c.status]}</span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{c.title}</span>
                  {!c.required && <span className="section-label">[ optional ]</span>}
                </div>
                {c.detail && <p className="mt-1 break-words text-sm text-text-muted">{c.detail}</p>}
                {c.fix && c.status !== 'pass' && <p className="mt-1 text-sm text-text">{c.fix}</p>}
                {c.action && (
                  <div className="mt-3">
                    <Button disabled={busy === c.id} onClick={() => act(c)}>
                      {busy === c.id ? 'Working…' : c.action === 'login' ? (c.status === 'pass' ? 'Sign in again' : 'Open sign-in window') : 'Test the model'}
                    </Button>
                  </div>
                )}
                {notes[c.id] && (
                  <div className="mt-3">
                    <Notice tone={notes[c.id].tone}>{notes[c.id].text}</Notice>
                  </div>
                )}
              </div>
            </div>
          </li>
        ))}
      </ul>
    </div>
  );
};
