import React, { useEffect, useState } from 'react';
import { api, type RunCompareResult, type RunMeta, type RunSummary } from './api';
import { Button, Card, Notice } from './ui';
import { useEvents } from './hooks';
import { EventFeed } from './EventFeed';
import { ReportCard } from './ReportCard';
import { ArtifactsCard, ProjectCard } from './ResultsCards';
import { InsightsCard } from './InsightsCard';

export const HistoryView: React.FC<{ running: boolean; onResumed: () => void }> = ({ running, onResumed }) => {
  const [runs, setRuns] = useState<RunSummary[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [search, setSearch] = useState('');
  const [meta, setMeta] = useState<RunMeta | null>(null);
  const [tagDraft, setTagDraft] = useState('');
  const [verify, setVerify] = useState<string | null>(null);
  const [cmpB, setCmpB] = useState<string>('');
  const [cmp, setCmp] = useState<RunCompareResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);
  const events = useEvents(sel, false);

  useEffect(() => {
    api.runs().then(setRuns).catch((e: Error) => setErr(e.message));
  }, [running]);

  useEffect(() => {
    setMeta(null);
    setTagDraft('');
    if (!sel) return;
    let stop = false;
    api.runMeta(sel).then((m) => {
      if (!stop) {
        setMeta(m);
        setTagDraft(m.tags.join(', '));
      }
    }).catch(() => undefined);
    return () => void (stop = true);
  }, [sel]);

  const q = search.trim().toLowerCase();
  const visibleRuns = q
    ? runs.filter((r) => r.run_id.toLowerCase().includes(q) || (r.idea || '').toLowerCase().includes(q))
    : runs;

  return (
    <div className="space-y-5">
    <InsightsCard refreshKey={running} />
    <div className="grid gap-5 lg:grid-cols-[22rem_1fr]">
      <Card title="Past runs">
        {runs.length > 0 && (
          <input
            type="search"
            aria-label="Filter past runs"
            placeholder="Search runs…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="mb-3 w-full rounded-xl border border-border bg-surface px-3 py-1.5 text-xs"
          />
        )}
        {visibleRuns.length === 0 && <p className="text-sm text-text-muted">{runs.length === 0 ? 'No runs yet.' : 'No matching runs.'}</p>}
        <ul className="space-y-2">
          {visibleRuns.map((r) => (
            <li key={r.run_id}>
              <button
                onClick={() => {
                  setSel(r.run_id);
                  setVerify(null);
                  setCmp(null);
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
            <div className="flex flex-wrap gap-2">
              {runs.length > 1 && (
                <>
                  <select
                    aria-label="Compare against run"
                    className="min-h-9 rounded-full border border-border bg-surface px-3 text-xs"
                    value={cmpB}
                    onChange={(e) => setCmpB(e.target.value)}
                  >
                    <option value="">Compare with…</option>
                    {runs
                      .filter((x) => x.run_id !== sel)
                      .map((x) => (
                        <option key={x.run_id} value={x.run_id}>
                          {x.run_id}
                        </option>
                      ))}
                  </select>
                  <Button
                    disabled={!cmpB}
                    onClick={async () => {
                      if (!cmpB) return;
                      try {
                        setCmp(await api.compareRuns(sel, cmpB));
                      } catch (e) {
                        setErr((e as Error).message);
                      }
                    }}
                  >
                    Compare
                  </Button>
                </>
              )}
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
                    setCmp(null);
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
        {sel && meta && (
          <div className="mb-4 flex flex-wrap items-center gap-2 rounded-2xl border border-border px-3 py-2 text-xs">
            <Button
              onClick={async () => {
                try {
                  setMeta(await api.saveRunMeta(sel, { pinned: !meta.pinned }));
                } catch (e) {
                  setErr((e as Error).message);
                }
              }}
            >
              {meta.pinned ? 'Unpin' : 'Pin'}
            </Button>
            <input
              type="text"
              aria-label="Run tags"
              placeholder="tags: fast, demo"
              value={tagDraft}
              onChange={(e) => setTagDraft(e.target.value)}
              className="min-w-[10rem] flex-1 rounded-xl border border-border bg-surface px-2.5 py-1 font-mono text-xs"
            />
            <Button
              onClick={async () => {
                try {
                  const tags = tagDraft.split(',').map((t) => t.trim()).filter(Boolean);
                  const next = await api.saveRunMeta(sel, { tags });
                  setMeta(next);
                  setTagDraft(next.tags.join(', '));
                } catch (e) {
                  setErr((e as Error).message);
                }
              }}
            >
              Save tags
            </Button>
          </div>
        )}
        {cmp && (
          <div className="mb-4 rounded-2xl border border-border p-4 text-xs">
            <div className="mb-2 font-mono text-text-muted">
              Compare {cmp.a.run_id} vs {cmp.b.run_id}
            </div>
            <div className="grid gap-2 sm:grid-cols-3">
              <div>Steps: {cmp.a.steps ?? '?'} → {cmp.b.steps ?? '?'}</div>
              <div>Tokens: {cmp.a.tokens_total ?? '?'} → {cmp.b.tokens_total ?? '?'}</div>
              <div>Files: {cmp.a.file_count} → {cmp.b.file_count}</div>
            </div>
            {cmp.highlights.length > 0 && (
              <ul className="mt-2 list-disc pl-5 text-text-muted">
                {cmp.highlights.map((h, i) => (
                  <li key={i}>{h}</li>
                ))}
              </ul>
            )}
          </div>
        )}
        {sel && <ReportCard runId={sel} ready />}
        {sel && <ProjectCard runId={sel} ready />}
        {sel && <ArtifactsCard runId={sel} ready />}
        {sel && <EventFeed events={events} follow={false} />}
      </Card>
    </div>
    </div>
  );
};
