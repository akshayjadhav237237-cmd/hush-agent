import React, { useEffect, useState } from 'react';
import { Card } from './ui';

/** Shows the plain-language end-of-run report (REPORT.md) once it exists. */
export const ReportCard: React.FC<{ runId: string | null; ready: boolean }> = ({ runId, ready }) => {
  const [text, setText] = useState<string | null>(null);

  useEffect(() => {
    setText(null);
    if (!runId || !ready) return;
    let stop = false;
    fetch(`/api/runs/${runId}/report`)
      .then((r) => (r.ok ? r.text() : null))
      .then((t) => {
        if (!stop) setText(t);
      })
      .catch(() => undefined);
    return () => void (stop = true);
  }, [runId, ready]);

  if (!text) return null;
  return (
    <Card title="Run report">
      <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-words font-mono text-xs text-text-muted">{text}</pre>
    </Card>
  );
};
