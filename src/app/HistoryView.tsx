import React, { useEffect, useRef, useState } from 'react';
import { api, type RunSummary } from './api';
import { Button, Card, Notice } from './ui';
import { useEvents } from './hooks';
import { EventFeed } from './EventFeed';
import { ReportCard } from './ReportCard';
import { ArtifactsCard, ProjectCard } from './ResultsCards';
import { InsightsCard } from './InsightsCard';
import { AuditLogViewer, SafetySummaryCard, VerifyStatusBanner, type VerifyState } from './SafetyPanel';

export const HistoryView: React.FC<{ running: boolean; onResumed: () => void }> = ({ running, onResumed }) => {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [verifyState, setVerifyState] = useState<VerifyState>({ status: 'idle' });
  const [logMode, setLogMode] = useState<'audit' | 'feed'>('audit');
  const [err, setErr] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const selRef = useRef<string | null>(null);
  const events = useEvents(sel, false);

  selRef.current = sel;

  useEffect(() => {
    api.runs().then(setRuns).catch((e: Error) => setErr(e.message));
  }, [running]);

  useEffect(() => {
    if (confirmDelete !== null && (confirmDelete !== sel || !runs.some((r) => r.run_id === confirmDelete))) {
      setConfirmDelete(null);
    }
  }, [confirmDelete, runs, sel]);

  const selectRun = (runId: string) => {
    setSel(runId);
    setVerifyState({ status: 'idle' });
    setConfirmDelete(null);
    setErr(null);
  };

  const handleVerify = async () => {
    if (!sel) return;
    const target = sel;
    setVerifyState({ status: 'checking' });
    try {
      const v = await api.verify(target);
      if (selRef.current !== target) return;
      if (v.ok) {
        setVerifyState({ status: 'verified', events: v.events });
      } else {
        setVerifyState({ status: 'broken', events: v.events, error: v.error ?? 'Unknown error' });
      }
    } catch (e) {
      if (selRef.current !== target) return;
      setVerifyState({ status: 'error', error: e instanceof Error ? e.message : String(e) });
    }
  };

  return (
    <div className="space-y-5">
      <div className="grid gap-5 xl:grid-cols-[1.2fr_1fr]">
        <InsightsCard refreshKey={running} />
        <SafetySummaryCard refreshKey={running} />
      </div>
      <div className="grid gap-5 lg:grid-cols-[22rem_1fr]">
        <Card title="Past runs">
          {runs.length === 0 && <p className="text-sm text-text-muted">No runs yet.</p>}
          <ul className="space-y-2">
            {runs.map((r) => (
              <li key={r.run_id}>
                <button
                  onClick={() => selectRun(r.run_id)}
                  className={`w-full rounded-2xl border p-3.5 text-left ${sel === r.run_id ? 'border-accent' : 'border-border-subtle hover:bg-surface-2'}`}
                >
                  <div className="font-mono text-xs text-text-muted">{r.run_id} · {r.mode ?? '?'}</div>
                  <div className="truncate text-sm">{r.idea || '(no description)'}</div>
                  <div className="text-xs text-text-muted">step {r.step} · {r.outcome ?? 'empty'}</div>
                </button>
              </li>
            ))}
          </ul>
        </Card>
        <Card
          title={sel ? `Run ${sel}` : 'Select a run'}
          right={
            sel && (
              <div className="flex flex-wrap gap-2">
                <Button disabled={verifyState.status === 'checking'} onClick={handleVerify}>
                  {verifyState.status === 'checking' ? 'Verifying…' : 'Verify hash chain'}
                </Button>
                <Button disabled={running} onClick={async () => {
                  try { await api.start('', sel); onResumed(); } catch (e) { setErr((e as Error).message); }
                }}>Resume</Button>
                <Button
                  tone="danger"
                  disabled={running && sel === runs[0]?.run_id}
                  onClick={async () => {
                    if (confirmDelete !== sel) {
                      setConfirmDelete(sel);
                      return;
                    }
                    try {
                      await api.deleteRun(sel);
                      setRuns((r) => r.filter((x) => x.run_id !== sel));
                      setSel(null);
                      setVerifyState({ status: 'idle' });
                      setConfirmDelete(null);
                    } catch (e) {
                      setConfirmDelete(null);
                      setErr((e as Error).message);
                    }
                  }}
                >
                  {confirmDelete === sel ? 'Really delete?' : 'Delete'}
                </Button>
              </div>
            )
          }
        >
          {err && <div className="mb-3"><Notice tone="error">{err}</Notice></div>}
          <VerifyStatusBanner state={verifyState} />
          {sel && <ReportCard runId={sel} ready />}
          {sel && <ProjectCard runId={sel} ready />}
          {sel && <ArtifactsCard runId={sel} ready />}
          {sel && (
            <div className="mt-4">
              <div className="inline-flex rounded-full border border-border-subtle bg-surface-2 p-1 text-xs">
                <button
                  type="button"
                  onClick={() => setLogMode('audit')}
                  className={`rounded-full px-3 py-1 transition ${logMode === 'audit' ? 'bg-surface font-medium text-text' : 'text-text-muted hover:text-text'}`}
                >
                  Audit log
                </button>
                <button
                  type="button"
                  onClick={() => setLogMode('feed')}
                  className={`rounded-full px-3 py-1 transition ${logMode === 'feed' ? 'bg-surface font-medium text-text' : 'text-text-muted hover:text-text'}`}
                >
                  Timeline
                </button>
              </div>
              {logMode === 'audit' ? (
                <AuditLogViewer events={events} />
              ) : (
                <div className="mt-3">
                  <EventFeed events={events} follow={false} />
                </div>
              )}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
};
