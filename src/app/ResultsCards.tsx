import React, { useEffect, useState } from 'react';
import { api, type ArtifactInfo, type ProjectInfo } from './api';
import { Button, Card, Notice } from './ui';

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
    api
      .artifacts(runId)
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
    if (!runId) return;
    setOpen(name);
    setText('Loading…');
    api
      .artifact(runId, name)
      .then(setText)
      .catch(() => setText('Could not load this file.'));
  };

  if (items.length === 0) return null;
  return (
    <Card title="What it wrote">
      <ul className="space-y-2">
        {items.map((a) => (
          <li key={a.name} className="rounded-2xl border border-border">
            <button
              type="button"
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

/** The project the run built, with buttons to open it. */
export const ProjectCard: React.FC<{ runId: string | null; ready: boolean }> = ({ runId, ready }) => {
  const [info, setInfo] = useState<ProjectInfo | null>(null);
  const [msg, setMsg] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);

  useEffect(() => {
    setInfo(null);
    setMsg(null);
    if (!runId || !ready) return;
    let stop = false;
    api
      .project(runId)
      .then((p) => {
        if (!stop) setInfo(p);
      })
      .catch(() => undefined);
    return () => void (stop = true);
  }, [runId, ready]);

  const open = async (target: 'folder' | 'index') => {
    try {
      const j = await api.openProject(runId, target);
      setMsg({ tone: 'ok', text: j.detail ?? 'Opened.' });
    } catch (e) {
      setMsg({ tone: 'error', text: (e as Error).message });
    }
  };

  const download = async () => {
    if (!runId) return;
    try {
      const blob = await api.downloadProject(runId);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `hush-project-${runId}.zip`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setMsg({ tone: 'error', text: (e as Error).message || 'Could not prepare the download.' });
    }
  };

  if (!info || !info.exists || info.total_files === 0) return null;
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
      <ul className="mt-4 max-h-56 space-y-1 overflow-auto font-mono text-xs text-text-muted">
        {info.files.map((f) => (
          <li key={f.path} className="flex justify-between gap-3">
            <span className="min-w-0 break-all">{f.path}</span>
            <span className="shrink-0">{f.size.toLocaleString()} B</span>
          </li>
        ))}
        {info.total_files > info.files.length && <li>… and {info.total_files - info.files.length} more</li>}
      </ul>
    </Card>
  );
};
