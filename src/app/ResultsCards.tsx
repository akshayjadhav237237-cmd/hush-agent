import React, { useEffect, useState } from 'react';
import { Button, Card, Notice } from './ui';

interface ArtifactInfo {
  name: string;
  chars: number;
}

interface ProjectInfo {
  path: string;
  exists: boolean;
  files: { path: string; size: number }[];
  total_files: number;
  has_index: boolean;
}

const LABELS: Record<string, string> = {
  claude_bootstrap: 'First prompt to Claude',
  research_prompt: 'Research prompt (written by Claude)',
  research_report: 'Research report (from Gemini)',
};

const label = (name: string): string => {
  if (LABELS[name]) return LABELS[name];
  const build = name.match(/^build_prompt_(\d)$/);
  if (build) return `Build prompt ${build[1]} (for Antigravity)`;
  const report = name.match(/^build_report_(\d)$/);
  return report ? `Project snapshot after round ${report[1]}` : name;
};

/** The prompts and reports a run saved, readable in place. */
export const ArtifactsCard: React.FC<{ runId: string | null; ready: boolean }> = ({ runId, ready }) => {
  const [items, setItems] = useState<ArtifactInfo[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [text, setText] = useState('');

  useEffect(() => {
    setItems([]);
    setOpen(null);
    if (!runId || !ready) return;
    let stop = false;
    fetch(`/api/runs/${runId}/artifacts`)
      .then((r) => (r.ok ? (r.json() as Promise<ArtifactInfo[]>) : []))
      .then((l) => {
        if (!stop) setItems(l);
      })
      .catch(() => undefined);
    return () => void (stop = true);
  }, [runId, ready]);

  const toggle = (name: string) => {
    if (open === name) {
      setOpen(null);
      return;
    }
    setOpen(name);
    setText('Loading…');
    fetch(`/api/runs/${runId}/artifacts/${name}`)
      .then((r) => (r.ok ? r.text() : 'Could not load this one.'))
      .then(setText)
      .catch(() => setText('Could not load this one.'));
  };

  if (items.length === 0) return null;
  return (
    <Card title="What it wrote">
      <ul className="space-y-2">
        {items.map((a) => (
          <li key={a.name} className="rounded-2xl border border-border">
            <button
              className="flex w-full items-center justify-between gap-3 px-4 py-3 text-left text-sm"
              aria-expanded={open === a.name}
              onClick={() => toggle(a.name)}
            >
              <span>{label(a.name)}</span>
              <span className="font-mono text-xs text-text-muted">{a.chars.toLocaleString()} chars</span>
            </button>
            {open === a.name && (
              <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words border-t border-border px-4 py-3 font-mono text-xs text-text-muted">
                {text}
              </pre>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
};

/** The project the run built, with buttons to open it and an inline redacted file previewer. */
export const ProjectCard: React.FC<{ runId: string | null; ready: boolean }> = ({ runId, ready }) => {
  const [info, setInfo] = useState<ProjectInfo | null>(null);
  const [msg, setMsg] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);
  const [filter, setFilter] = useState('');
  const [previewPath, setPreviewPath] = useState<string | null>(null);
  const [previewText, setPreviewText] = useState('');
  const [previewLang, setPreviewLang] = useState('');

  useEffect(() => {
    setInfo(null);
    setMsg(null);
    setFilter('');
    setPreviewPath(null);
    setPreviewText('');
    setPreviewLang('');
    if (!runId || !ready) return;
    let stop = false;
    fetch(`/api/runs/${runId}/project`)
      .then((r) => (r.ok ? (r.json() as Promise<ProjectInfo>) : null))
      .then((p) => {
        if (!stop) setInfo(p);
      })
      .catch(() => undefined);
    return () => void (stop = true);
  }, [runId, ready]);

  const toggleFile = async (relPath: string) => {
    if (!runId) return;
    if (previewPath === relPath) {
      setPreviewPath(null);
      return;
    }
    setPreviewPath(relPath);
    setPreviewText('Loading…');
    setPreviewLang('');
    try {
      const r = await fetch(`/api/runs/${runId}/file?path=${encodeURIComponent(relPath)}`);
      if (!r.ok) {
        const j = (await r.json().catch(() => ({}))) as { detail?: string };
        setPreviewText(j.detail ?? 'Could not preview this file.');
        return;
      }
      const data = (await r.json()) as { content: string; language: string; truncated?: boolean };
      setPreviewLang(data.language);
      setPreviewText(data.content + (data.truncated ? '\n\n… (truncated)' : ''));
    } catch {
      setPreviewText('Could not preview this file.');
    }
  };

  const open = async (target: 'folder' | 'index') => {
    try {
      const r = await fetch('/api/actions/open-project', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ run_id: runId, target }),
      });
      const j = (await r.json()) as { detail?: string };
      setMsg({ tone: r.ok ? 'ok' : 'error', text: j.detail ?? 'Done.' });
    } catch (e) {
      setMsg({ tone: 'error', text: (e as Error).message });
    }
  };

  const download = async () => {
    try {
      const r = await fetch(`/api/runs/${runId}/download`);
      if (!r.ok) {
        const j = (await r.json().catch(() => ({}))) as { detail?: string };
        setMsg({ tone: 'error', text: j.detail ?? 'Could not prepare the download.' });
        return;
      }
      const url = URL.createObjectURL(await r.blob());
      const a = document.createElement('a');
      a.href = url;
      a.download = `hush-project-${runId}.zip`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setMsg({ tone: 'error', text: (e as Error).message });
    }
  };

  if (!info || !info.exists || info.total_files === 0) return null;
  const q = filter.trim().toLowerCase();
  const visibleFiles = q ? info.files.filter((f) => f.path.toLowerCase().includes(q)) : info.files;
  return (
    <Card title="What it built">
      <p className="break-all font-mono text-xs text-text-muted">{info.path}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button onClick={() => open('folder')}>Open folder</Button>
        {info.has_index && <Button onClick={() => open('index')}>Open in browser</Button>}
        <Button onClick={download}>Download .zip</Button>
      </div>
      {msg && (
        <div className="mt-3">
          <Notice tone={msg.tone}>{msg.text}</Notice>
        </div>
      )}
      {info.files.length > 5 && (
        <input
          type="search"
          aria-label="Filter project files"
          placeholder="Filter files…"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          className="mt-3 w-full rounded-xl border border-border bg-surface px-3 py-1.5 font-mono text-xs"
        />
      )}
      <ul className="mt-4 max-h-56 space-y-1 overflow-auto font-mono text-xs text-text-muted">
        {visibleFiles.map((f) => (
          <li key={f.path}>
            <button
              type="button"
              onClick={() => toggleFile(f.path)}
              className={`flex w-full justify-between gap-3 rounded-lg px-2 py-1 text-left hover:bg-surface-2 ${previewPath === f.path ? 'bg-surface-2 text-text' : ''}`}
            >
              <span className="min-w-0 break-all">{f.path}</span>
              <span className="shrink-0">{f.size.toLocaleString()} B</span>
            </button>
          </li>
        ))}
        {info.total_files > info.files.length && <li className="px-2">… and {info.total_files - info.files.length} more</li>}
      </ul>
      {previewPath && (
        <div className="mt-3 overflow-hidden rounded-2xl border border-border">
          <div className="flex items-center justify-between gap-2 border-b border-border bg-surface-2 px-3 py-1.5 font-mono text-xs">
            <span className="truncate">{previewPath}</span>
            <span className="shrink-0 text-text-muted">{previewLang || 'text'}</span>
          </div>
          <pre className="max-h-72 overflow-auto whitespace-pre-wrap break-words px-3 py-2 font-mono text-xs text-text-muted">
            {previewText}
          </pre>
        </div>
      )}
    </Card>
  );
};
