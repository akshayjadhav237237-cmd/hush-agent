import React, { useEffect, useState } from 'react';
import { api, type RunSummary } from './api';
import { Button, Card, Notice } from './ui';
import { useEvents } from './hooks';
import { EventFeed } from './EventFeed';
import { ReportCard } from './ReportCard';
import { ArtifactsCard, ProjectCard } from './ResultsCards';
import { InsightsCard } from './InsightsCard';
import { UsageCard } from './UsageCard';

export const HistoryView: React.FC<{ running: boolean; onResumed: () => void }> = ({ running, onResumed }) => {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [verify, setVerify] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const events = useEvents(sel, false);

  useEffect(() => {
    api.runs().then(setRuns).catch((e: Error) => setErr(e.message));
  }, [running]);

  return (
    <div className="space-y-5">
    <InsightsCard refreshKey={running} />
    <UsageCard refreshKey={running} />
    <div className="grid gap-5 lg:grid-cols-[22rem_1fr]">
      <Card title="Past runs">
        {runs.length === 0 && <p className="text-sm text-text-muted">No runs yet.</p>}
        <ul className="space-y-2">
          {runs.map((r) => (
            <li key={r.run_id}>
              <button
                onClick={() => {
                  setSel(r.run_id);
                  setVerify(null);
                }}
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
            <div className="flex gap-2">
              <Button onClick={async () => {
                const v = await api.verify(sel);
                setVerify(v.ok ? `Audit chain intact (${v.events} events)` : `Audit check failed: ${v.error}`);
              }}>Verify audit</Button>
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
                    setConfirmDelete(null);
                  } catch (e) {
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
        {err && <Notice tone="error">{err}</Notice>}
        {verify && <p className="mb-3 text-sm">{verify}</p>}
        {sel && <ReportCard runId={sel} ready />}
        {sel && <ProjectCard runId={sel} ready />}
        {sel && <ArtifactsCard runId={sel} ready />}
        {sel && <EventFeed events={events} follow={false} />}
      </Card>
    </div>
    </div>
  );
};
