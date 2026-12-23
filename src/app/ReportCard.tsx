import React, { useEffect, useState } from 'react';
import { api, type ProjectVerifyResult, type RunDiagnosis } from './api';
import { Button, Card } from './ui';

/** Shows the plain-language end-of-run report (REPORT.md) with diagnosis, verify, export ZIP, and Markdown copy actions. */
export const ReportCard: React.FC<{ runId: string | null; ready: boolean }> = ({ runId, ready }) => {
  const [text, setText] = useState<string | null>(null);
  const [verifyRes, setVerifyRes] = useState<ProjectVerifyResult | null>(null);
  const [diagnosis, setDiagnosis] = useState<RunDiagnosis | null>(null);
  const [copyNote, setCopyNote] = useState<string | null>(null);

  useEffect(() => {
    setText(null);
    setVerifyRes(null);
    setDiagnosis(null);
    setCopyNote(null);
    if (!runId || !ready) return;
    let stop = false;
    fetch(`/api/runs/${runId}/report`)
      .then((r) => (r.ok ? r.text() : null))
      .then((t) => {
        if (!stop) setText(t);
      })
      .catch(() => undefined);
    api.runDiagnosis(runId)
      .then((d) => {
        if (!stop) setDiagnosis(d);
      })
      .catch(() => undefined);
    return () => void (stop = true);
  }, [runId, ready]);

  if (!text || !runId) return null;

  const copyMarkdown = async () => {
    try {
      const res = await fetch(`/api/runs/${runId}/report.md`);
      if (!res.ok) throw new Error('Could not build Markdown report');
      const md = await res.text();
      await navigator.clipboard.writeText(md);
      setCopyNote('Copied');
      setTimeout(() => setCopyNote(null), 2000);
    } catch {
      setCopyNote('Copy failed');
    }
  };

  return (
    <Card
      title="Run report"
      right={
        <div className="flex flex-wrap gap-2">
          <Button
            onClick={async () => {
              try {
                setVerifyRes(await api.verifyProject(runId));
              } catch {
                setVerifyRes(null);
              }
            }}
          >
            Check output
          </Button>
          <Button onClick={copyMarkdown}>{copyNote ?? 'Copy Markdown'}</Button>
          <a
            href={`/api/runs/${runId}/export.zip`}
            className="inline-flex min-h-9 items-center rounded-full border border-border px-3 text-xs font-medium hover:bg-surface-2"
          >
            Download ZIP
          </a>
        </div>
      }
    >
      {diagnosis && diagnosis.category !== 'success' && (
        <p className="mb-3 rounded-xl border border-warning/40 bg-warning/10 px-3 py-2 text-xs">
          <span className="font-semibold">{diagnosis.title}</span> — {diagnosis.hint}
        </p>
      )}
      {verifyRes && (
        <p className="mb-3 rounded-xl border border-border px-3 py-2 text-xs">
          <span className="font-mono uppercase">{verifyRes.status}</span> · {verifyRes.summary}
        </p>
      )}
      <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-words font-mono text-xs text-text-muted">{text}</pre>
    </Card>
  );
};
