import React, { useEffect, useMemo, useState } from 'react';
import type { AuditEvent } from './api';
import { Card } from './ui';

const STAGES = ['Research brief', 'Deep research', 'Build prompt', 'Build', 'Review'];

interface FrameMeta {
  label?: string;
  source?: string;
  time?: number;
  step?: number | null;
  src?: string;
}

const asText = (v: unknown): string => (typeof v === 'string' ? v : '');

/** Which of the five workflow stages a tool call belongs to. */
export function stageOf(tool: string, args: Record<string, unknown>): number | null {
  const app = asText(args.app).toLowerCase();
  const artifact = asText(args.artifact_name);
  if (tool.startsWith('antigravity_') || tool === 'write_file' || tool === 'run_cmd') return 3;
  if (tool === 'list_files' || tool === 'read_file') return 4;
  if (tool === 'snapshot_project' || tool.startsWith('graph_')) return 4;
  if (tool.startsWith('browser_')) {
    if (app === 'gemini' || artifact === 'research_report') return 1;
    if (artifact.startsWith('build_report')) return 4;
    if (artifact === 'claude_bootstrap' || artifact === 'research_prompt') return 0;
    if (artifact.startsWith('build_prompt')) return 2;
    return app === 'claude' ? 2 : null;
  }
  return null;
}

/** A plain-English sentence for what the agent just did. */
export function describe(tool: string, args: Record<string, unknown>): string {
  const app = asText(args.app) || 'the browser';
  switch (tool) {
    case 'browser_send_artifact':
    case 'browser_send_prompt':
      return `Sending a prompt to ${app}`;
    case 'browser_wait_done':
      return `Waiting for ${app} to finish answering`;
    case 'browser_get_reply':
      return `Reading ${app}'s answer`;
    case 'browser_select_mode':
      return `Switching ${app} to ${asText(args.mode) || 'a mode'}`;
    case 'antigravity_open_workspace':
      return 'Opening the project in Antigravity';
    case 'antigravity_send_artifact':
      return 'Handing the build prompt to Antigravity';
    case 'antigravity_wait_done':
      return 'Waiting for Antigravity to finish building';
    case 'snapshot_project':
      return 'Summarising the project for Claude';
    case 'write_file':
      return `Writing ${asText(args.path) || 'a file'}`;
    case 'read_file':
      return `Reading ${asText(args.path) || 'a file'}`;
    case 'list_files':
      return 'Looking at the project files';
    case 'run_cmd':
      return `Running: ${asText(args.command).slice(0, 60)}`;
    case 'notify_human':
      return 'Asking you a question';
    case 'screenshot':
      return 'Looking at the screen';
    case 'finish':
      return 'Finishing up';
    default:
      return tool.startsWith('graph_') ? 'Mapping the code with Graphify' : `Running ${tool}`;
  }
}

export const LiveView: React.FC<{ runId: string | null; events: AuditEvent[]; running: boolean; hasFrame?: boolean }> = ({
  runId,
  events,
  running,
  hasFrame = false,
}) => {
  const [meta, setMeta] = useState<FrameMeta | null>(null);

  useEffect(() => {
    setMeta(null);
    if (!runId || !hasFrame) return;
    let stop = false;
    const tick = () =>
      fetch(`/api/runs/${runId}/frame.json`)
        .then((r) => (r.ok ? (r.json() as Promise<FrameMeta>) : null))
        .then((m) => {
          if (!stop && m) setMeta((prev) => (prev?.time === m.time ? prev : m));
        })
        .catch(() => undefined);
    tick();
    if (!running) return () => void (stop = true);
    const t = setInterval(() => {
      if (!document.hidden) tick();
    }, 2000);
    return () => {
      stop = true;
      clearInterval(t);
    };
  }, [runId, running, hasFrame]);

  const { stage, now } = useMemo(() => {
    let stageIdx = -1;
    let sentence = running ? 'Starting up' : 'Idle';
    for (const e of events) {
      if (e.event !== 'tool_call') continue;
      const tool = asText(e.fields.tool);
      const args = (e.fields.args ?? {}) as Record<string, unknown>;
      const s = stageOf(tool, args);
      if (s !== null) stageIdx = s;
      if (tool !== 'screenshot') sentence = describe(tool, args);
    }
    return { stage: stageIdx, now: sentence };
  }, [events, running]);

  return (
    <Card title="Live view">
      <p className="mb-3 text-sm">
        <span className={running ? 'text-accent' : 'text-text-muted'}>{now}</span>
      </p>
      <ol className="mb-4 flex flex-wrap gap-2" aria-label="Workflow stage">
        {STAGES.map((name, i) => (
          <li
            key={name}
            aria-current={i === stage ? 'step' : undefined}
            className={`rounded-full border px-3 py-1 text-xs ${
              i === stage ? 'border-accent text-accent' : i < stage ? 'border-white/15 text-text' : 'border-white/10 text-text-muted'
            }`}
          >
            {name}
          </li>
        ))}
      </ol>
      {meta && runId ? (
        <figure>
          <img
            src={meta.src ?? `/api/runs/${runId}/frame.png?t=${meta.time ?? 0}`}
            alt={meta.label || 'What the agent is looking at'}
            className="w-full rounded-2xl border border-border"
          />
          <figcaption className="mt-2 font-mono text-xs text-text-muted">
            {meta.source === 'browser' ? 'Background browser' : 'Desktop'} · {meta.label}
          </figcaption>
        </figure>
      ) : (
        <p className="rounded-2xl border border-border p-6 text-center text-sm text-text-muted">
          {runId ? 'No picture yet. It appears once the agent opens a page or takes a screenshot.' : 'Start a run to watch it work.'}
        </p>
      )}
    </Card>
  );
};
