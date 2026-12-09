export type RunState = 'idle' | 'running' | 'finished' | 'stopped' | 'killed' | 'failsafe' | 'max_steps' | 'quota_exhausted' | 'error';

export interface InFlightTool {
  seq: number;
  tool: string;
  stage: string | null;
  ts?: string;
}

export interface Status {
  state: RunState;
  run_id: string | null;
  exit_code: number | null;
  started_at: number | null;
  idea: string | null;
  step: number;
  pipeline_phase: string | null;
  current_stage?: string | null;
  in_flight_tool?: InFlightTool | null;
  quota_message?: string | null;
  model_fallback?: { from_model: string; to_model: string } | null;
  question: { seq: number; message: string } | null;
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
  plan_only: boolean;
  log_text: boolean;
  use_pipeline: boolean;
}

export interface ScreenshotPayload {
  enabled: boolean;
  available: boolean;
  run_id: string | null;
  filename: string | null;
  updated_at: string | null;
  data_url: string | null;
  notice: string;
}

export interface HealthCheckItem {
  label: string;
  name: string;
  status: 'PASS' | 'WARN' | 'FAIL' | 'UNKNOWN';
  detail: string;
}

export interface HealthSummary {
  available: boolean;
  timestamp: string | null;
  overall: string;
  file?: string | null;
  checks: HealthCheckItem[];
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

async function call<T>(method: string, url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method,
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
  stop: () => call<Status>('POST', '/api/runs/stop'),
  answer: (text: string) => call<Status>('POST', '/api/runs/answer', { text }),
  liveEvents: (after: number, runId?: string | null) =>
    call<AuditEvent[]>('GET', runId ? `/api/events?after=${after}&run_id=${encodeURIComponent(runId)}` : `/api/events?after=${after}`),
  events: (id: string, after: number) => call<AuditEvent[]>('GET', `/api/runs/${id}/events?after=${after}`),
  runs: () => call<RunSummary[]>('GET', '/api/runs'),
  verify: (id: string) => call<{ ok: boolean; events: number; error: string | null }>('GET', `/api/runs/${id}/verify`),
  pipeline: () => call<{ pipeline: Pipeline; default: Pipeline; preview: string }>('GET', '/api/pipeline'),
  savePipeline: (p: Pipeline) => call<{ pipeline: Pipeline; preview: string }>('PUT', '/api/pipeline', p),
  previewPipeline: (p: Pipeline) => call<{ preview: string }>('POST', '/api/pipeline/preview', p),
  settings: () => call<{ settings: Settings; secrets: Record<string, boolean> }>('GET', '/api/settings'),
  saveSettings: (s: Settings) => call<{ settings: Settings }>('PUT', '/api/settings', s),
  saveSecrets: (s: Record<string, string>) => call<Record<string, boolean>>('PUT', '/api/secrets', s),
  screenshot: (runId?: string | null) =>
    call<ScreenshotPayload>('GET', runId ? `/api/screenshot?run_id=${encodeURIComponent(runId)}` : '/api/screenshot'),
  toggleScreenshots: (enabled: boolean) => call<ScreenshotPayload>('POST', '/api/screenshot/toggle', { enabled }),
  health: () => call<HealthSummary>('GET', '/api/health'),
  doctor: () => call<{ exit_code: number; output: string }>('POST', '/api/doctor'),
};
