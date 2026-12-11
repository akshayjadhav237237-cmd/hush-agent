export type RunState = 'idle' | 'running' | 'finished' | 'stopped' | 'killed' | 'failsafe' | 'max_steps' | 'error';

export interface Status {
  state: RunState;
  run_id: string | null;
  exit_code: number | null;
  started_at: number | null;
  idea: string | null;
  step: number;
  pipeline_phase: string | null;
  question: { seq: number; message: string } | null;
  paused?: boolean;
  console: string[];
}

export interface AuditEvent {
  seq: number;
  ts: string;
  t: number;
  event: string;
  fields: Record<string, unknown>;
}

export interface Stage {
  id: string;
  title: string;
  agent: string;
  enabled: boolean;
  instructions: string;
}

export interface Pipeline {
  version: number;
  max_build_rounds: number;
  stages: Stage[];
}

export interface Settings {
  provider: 'gemma' | 'openai';
  model: string;
  max_steps: number;
  demo: boolean;
  demo_answer: string;
  demo_limit: boolean;
  background: boolean;
  engine: 'desktop' | 'api';
  plan_only: boolean;
  log_text: boolean;
  use_pipeline: boolean;
}

export interface RunSummary {
  run_id: string;
  idea: string;
  step: number;
  phase: string;
  mode: string | null;
  events: number;
  last_event: string | null;
  outcome: string | null;
}

const REQUEST_TIMEOUT_MS = 20000;

export interface ReadinessCheck {
  id: string;
  title: string;
  status: 'pass' | 'warn' | 'fail';
  detail: string;
  fix: string;
  action: '' | 'login' | 'test_model';
  required: boolean;
}

export interface Readiness {
  ready: boolean;
  passed: number;
  total: number;
  missing: string[];
  checks: ReadinessCheck[];
}

async function call<T>(method: string, url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method,
    signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail);
    } catch {
      /* keep statusText */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  status: () => call<Status>('GET', '/api/status'),
  start: (idea: string, resume?: string) => call<Status>('POST', '/api/runs', { idea, resume }),
  pause: (paused: boolean) => call<Status>('POST', '/api/runs/pause', { paused }),
  refineIdea: (idea: string) => call<{ brief: string }>('POST', '/api/ideas/refine', { idea }),
  note: (text: string) => call<{ detail: string }>('POST', '/api/runs/note', { text }),
  stop: () => call<Status>('POST', '/api/runs/stop'),
  answer: (text: string) => call<Status>('POST', '/api/runs/answer', { text }),
  events: (id: string, after: number) => call<AuditEvent[]>('GET', `/api/runs/${id}/events?after=${after}`),
  runs: () => call<RunSummary[]>('GET', '/api/runs'),
  deleteRun: (id: string) => call<{ detail: string }>('DELETE', `/api/runs/${id}`),
  verify: (id: string) => call<{ ok: boolean; events: number; error: string | null }>('GET', `/api/runs/${id}/verify`),
  pipeline: () => call<{ pipeline: Pipeline; default: Pipeline; preview: string }>('GET', '/api/pipeline'),
  savePipeline: (p: Pipeline) => call<{ pipeline: Pipeline; preview: string }>('PUT', '/api/pipeline', p),
  previewPipeline: (p: Pipeline) => call<{ preview: string }>('POST', '/api/pipeline/preview', p),
  settings: () => call<{ settings: Settings; secrets: Record<string, boolean> }>('GET', '/api/settings'),
  saveSettings: (s: Settings) => call<{ settings: Settings }>('PUT', '/api/settings', s),
  saveSecrets: (s: Record<string, string>) => call<Record<string, boolean>>('PUT', '/api/secrets', s),
  readiness: () => call<Readiness>('GET', '/api/readiness'),
  testModel: () => call<{ ok: boolean; detail: string; hint: string; model?: string }>('POST', '/api/readiness/model'),
  startLogin: () => call<{ detail: string }>('POST', '/api/actions/login'),
  doctor: () => call<{ exit_code: number; output: string }>('POST', '/api/doctor'),
};
