import React, { useEffect, useMemo, useState } from 'react';
import { ArrowDown, ArrowUp, ChevronDown, GripVertical } from 'lucide-react';
import { api, type Pipeline, type PipelinePresetSummary, type Stage } from './api';
import { Button, Card, Field, Notice, Toggle, inputCls } from './ui';

const AGENT_COLOR: Record<string, string> = {
  claude: 'text-warning',
  gemini: 'text-accent',
  antigravity: 'text-text',
  graphify: 'text-text-muted',
  hush: 'text-text-muted',
};

export const PipelineView: React.FC<{ locked: boolean }> = ({ locked }) => {
  const [pipe, setPipe] = useState<Pipeline | null>(null);
  const [saved, setSaved] = useState('');
  const [preview, setPreview] = useState('');
  const [fallback, setFallback] = useState<Pipeline | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [drag, setDrag] = useState<number | null>(null);
  const [presets, setPresets] = useState<PipelinePresetSummary[]>([]);
  const [msg, setMsg] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);

  useEffect(() => {
    api.pipeline().then((r) => {
      setPipe(r.pipeline);
      setSaved(JSON.stringify(r.pipeline));
      setFallback(r.default);
      setPreview(r.preview);
    }).catch((e: Error) => setMsg({ tone: 'error', text: e.message }));
    api.pipelinePresets().then(setPresets).catch(() => undefined);
  }, []);

  const dirty = useMemo(() => pipe !== null && JSON.stringify(pipe) !== saved, [pipe, saved]);

  useEffect(() => {
    if (!pipe) return;
    const t = setTimeout(() => {
      api.previewPipeline(pipe).then((r) => setPreview(r.preview)).catch(() => undefined);
    }, 300);
    return () => clearTimeout(t);
  }, [pipe]);

  if (!pipe) return <p className="text-text-muted">{msg ? msg.text : 'Loading…'}</p>;

  const setStages = (stages: Stage[]) => setPipe({ ...pipe, stages });
  const patch = (i: number, p: Partial<Stage>) => setStages(pipe.stages.map((s, j) => (j === i ? { ...s, ...p } : s)));
  const move = (from: number, to: number) => {
    if (to < 0 || to >= pipe.stages.length || from === to) return;
    const next = [...pipe.stages];
    const [item] = next.splice(from, 1);
    next.splice(to, 0, item);
    setStages(next);
  };

  const save = async () => {
    try {
      const r = await api.savePipeline(pipe);
      setPipe(r.pipeline);
      setSaved(JSON.stringify(r.pipeline));
      setMsg({ tone: 'ok', text: 'Saved. The next run will use this pipeline.' });
    } catch (e) {
      setMsg({ tone: 'error', text: (e as Error).message });
    }
  };

  let n = 0;
  return (
    <div className="grid gap-5 lg:grid-cols-[1fr_26rem]">
      <div className="space-y-4">
        {locked && <Notice tone="error">A run is in progress. Edits apply to the next run.</Notice>}
        <Card
          title="Stages"
          right={
            <div className="flex flex-wrap gap-2">
              {presets.length > 0 && (
                <select
                  aria-label="Load pipeline preset"
                  defaultValue=""
                  className="min-h-9 rounded-full border border-white/15 bg-white/5 px-3 text-xs text-text"
                  onChange={async (e) => {
                    const pid = e.target.value;
                    if (!pid) return;
                    try {
                      const chosen = await api.pipelinePreset(pid);
                      setPipe(chosen.pipeline);
                      setMsg({ tone: 'ok', text: `Loaded preset "${chosen.name}". Press Save to apply.` });
                    } catch (err) {
                      setMsg({ tone: 'error', text: (err as Error).message });
                    }
                    e.target.value = '';
                  }}
                >
                  <option value="">Presets…</option>
                  {presets.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              )}
              <Button
                onClick={() => {
                  const blob = new Blob([JSON.stringify(pipe, null, 2)], { type: 'application/json' });
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement('a');
                  a.href = url;
                  a.download = 'hush-pipeline.json';
                  a.click();
                  URL.revokeObjectURL(url);
                }}
              >
                Export
              </Button>
              <label className="cursor-pointer rounded-full border border-white/15 bg-white/5 px-4 py-2 text-sm font-medium text-text transition hover:bg-white/10 focus-within:outline focus-within:outline-2 focus-within:outline-accent">
                Import
                <input
                  type="file"
                  accept="application/json,.json"
                  className="sr-only"
                  aria-label="Import a pipeline file"
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    e.target.value = '';
                    if (!file) return;
                    try {
                      const imported = JSON.parse(await file.text()) as Pipeline;
                      await api.previewPipeline(imported); // the server validates it before we accept it
                      setPipe(imported);
                      setMsg({ tone: 'ok', text: 'Imported. Review it, then press Save to use it.' });
                    } catch (err) {
                      setMsg({ tone: 'error', text: `That file is not a valid pipeline: ${(err as Error).message}` });
                    }
                  }}
                />
              </label>
              <Button onClick={() => fallback && setPipe(fallback)}>Reset to default</Button>
              <Button tone="primary" disabled={!dirty} onClick={save}>Save</Button>
            </div>
          }
        >
          <ol className="space-y-2">
            {pipe.stages.map((s, i) => {
              if (s.enabled) n += 1;
              const isOpen = open === s.id;
              return (
                <li
                  key={s.id}
                  draggable
                  onDragStart={() => setDrag(i)}
                  onDragOver={(e) => e.preventDefault()}
                  onDrop={() => {
                    if (drag !== null) move(drag, i);
                    setDrag(null);
                  }}
                  onDragEnd={() => setDrag(null)}
                  className={`rounded-2xl border bg-bg ${drag === i ? 'border-accent' : 'border-border-subtle'} ${s.enabled ? '' : 'opacity-50'}`}
                >
                  <div className="flex items-center gap-2 p-3">
                    <GripVertical className="h-4 w-4 shrink-0 cursor-grab text-text-muted" aria-hidden />
                    <span className="w-6 shrink-0 text-center font-mono text-xs text-text-muted">{s.enabled ? n : '–'}</span>
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-sm font-medium">{s.title}</div>
                      <div className={`text-xs ${AGENT_COLOR[s.agent] ?? ''}`}>{s.agent}</div>
                    </div>
                    <button aria-label={`Move ${s.title} up`} disabled={i === 0} onClick={() => move(i, i - 1)} className="p-1 text-text-muted hover:text-text disabled:opacity-30">
                      <ArrowUp className="h-4 w-4" />
                    </button>
                    <button aria-label={`Move ${s.title} down`} disabled={i === pipe.stages.length - 1} onClick={() => move(i, i + 1)} className="p-1 text-text-muted hover:text-text disabled:opacity-30">
                      <ArrowDown className="h-4 w-4" />
                    </button>
                    <Toggle checked={s.enabled} onChange={(v) => patch(i, { enabled: v })} label={`Enable ${s.title}`} />
                    <button aria-label={`Edit ${s.title}`} aria-expanded={isOpen} onClick={() => setOpen(isOpen ? null : s.id)} className="p-1 text-text-muted hover:text-text">
                      <ChevronDown className={`h-4 w-4 transition ${isOpen ? 'rotate-180' : ''}`} />
                    </button>
                  </div>
                  {isOpen && (
                    <div className="space-y-3 border-t border-border-subtle p-3">
                      <Field label="Title">
                        <input className={inputCls} value={s.title} onChange={(e) => patch(i, { title: e.target.value })} />
                      </Field>
                      <Field label="Instructions for the agent" hint="Plain-language steps. Safety and human-escalation rules are always added automatically.">
                        <textarea className={`${inputCls} min-h-32 font-mono text-xs`} value={s.instructions} onChange={(e) => patch(i, { instructions: e.target.value })} />
                      </Field>
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
        </Card>
        <Card title="Limits">
          <Field label={`Max build rounds: ${pipe.max_build_rounds}`} hint="How many times Hush may loop Claude → Antigravity → Graphify.">
            <input type="range" min={1} max={10} value={pipe.max_build_rounds} onChange={(e) => setPipe({ ...pipe, max_build_rounds: Number(e.target.value) })} className="w-full accent-[#dedbc8]" />
          </Field>
        </Card>
        {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
      </div>
      <Card title="What the agent will be told" className="h-fit lg:sticky lg:top-4">
        <pre className="max-h-[36rem] overflow-auto whitespace-pre-wrap break-words font-mono text-xs text-text-muted">{preview}</pre>
      </Card>
    </div>
  );
};
