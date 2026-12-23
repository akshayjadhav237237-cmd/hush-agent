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
  has_frame?: boolean;
  has_report?: boolean;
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
  browser: 'auto' | 'chrome' | 'brave' | 'edge' | 'chromium';
  browser_path: string;
  import_profile: boolean;
  demo: boolean;
  demo_answer: string;
  demo_limit: boolean;
  background: boolean;
  engine: 'desktop' | 'api';
  plan_only: boolean;
  log_text: boolean;
  use_pipeline: boolean;
  /** Visible cursor and control window during real desktop runs. */
  show_overlay?: boolean;
  /** Blur screenshots outside the window being worked in. */
  privacy_shield?: boolean;
  /** Stop after this many model calls in one run (0 = no limit). */
  max_calls?: number;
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

/** Sent on `window` when the server answers 401, so the app can show the sign-in screen. */
export const UNAUTHORIZED_EVENT = 'hush:unauthorized';

export interface AuthStatus {
  required: boolean;
  authenticated: boolean;
}

export interface VersionInfo {
  version: string;
  python: string;
  repo: string;
  releases: string;
}

export interface UpdateCheck {
  ok: boolean;
  current: string;
  latest: string | null;
  update_available: boolean;
  url: string;
  detail: string;
}

export interface ActivityDay {
  day: string;
  runs: number;
  succeeded: number;
}

export interface Insights {
  runs: number;
  demo_runs: number;
  finished_runs: number;
  succeeded_runs: number;
  success_rate: number | null;
  total_seconds: number;
  avg_seconds_succeeded: number | null;
  tokens_in: number;
  tokens_out: number;
  human_asks: number;
  by_outcome: Record<string, number>;
  by_mode: Record<string, number>;
  activity: ActivityDay[];
  truncated: boolean;
}

export type Diagnostics = Record<string, unknown>;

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

export interface PipelinePresetSummary {
  id: string;
  name: string;
  description: string;
  max_build_rounds: number;
  enabled_stages: number;
}

export interface RunDiagnosis {
  category: string;
  severity: 'ok' | 'warn' | 'error';
  title: string;
  hint: string;
  evidence: string;
  exit_code: number | null;
}

export interface RunMeta {
  pinned: boolean;
  tags: string[];
  note: string;
}

export interface RunEstimate {
  engine: string;
  basis: 'heuristic' | 'history';
  sample_count: number;
  estimated_calls: { low: number; high: number };
  estimated_tokens_in: { low: number; high: number };
  estimated_tokens_out: { low: number; high: number };
  estimated_minutes: { low: number; high: number };
  estimated_cost_usd: { low: number; high: number } | null;
  note: string;
}

export interface ProjectVerifyResult {
  status: 'verified' | 'partial' | 'failed' | 'empty';
  passed: number;
  failed: number;
  skipped: number;
  checks: { name: string; status: string; detail: string; duration_ms: number }[];
  summary: string;
}

export interface RunCompareSummary {
  run_id: string;
  idea: string;
  exit_code: number | null;
  status: string;
  model: string | null;
  fallback_used: boolean;
  steps: number | null;
  tokens_in: number | null;
  tokens_out: number | null;
  tokens_total: number | null;
  duration_s: number | null;
  retries: number | null;
  human_asks: number | null;
  file_count: number;
  files: string[];
}

export interface RunCompareResult {
  a: RunCompareSummary;
  b: RunCompareSummary;
  deltas: {
    steps: number | null;
    tokens_total: number | null;
    duration_s: number | null;
    retries: number | null;
    human_asks: number | null;
    file_count: number;
  };
  files: { only_a: string[]; only_b: string[]; both: string[] };
  highlights: string[];
}

async function call<T>(method: string, url: string, body?: unknown): Promise<T> {
  const res = await fetch(url, {
    method,
    signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS),
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 401 && !url.startsWith('/api/auth/')) {
    window.dispatchEvent(new Event(UNAUTHORIZED_EVENT));
  }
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
  importProfile: (browser?: Settings['browser'], browser_path?: string) =>
    call<{
      ok: boolean;
      browser: string;
      display_name: string;
      source_profile: string | null;
      copied_count: number;
      skipped_files: string[];
      detail: string;
    }>('POST', '/api/actions/import-profile', { browser, browser_path }),
  doctor: () => call<{ exit_code: number; output: string }>('POST', '/api/doctor'),
  authStatus: () => call<AuthStatus>('GET', '/api/auth/status'),
  login: (token: string) => call<AuthStatus>('POST', '/api/auth/login', { token }),
  logout: () => call<AuthStatus>('POST', '/api/auth/logout'),
  version: () => call<VersionInfo>('GET', '/api/version'),
  checkForUpdate: () => call<UpdateCheck>('POST', '/api/version/check'),
  insights: () => call<Insights>('GET', '/api/insights'),
  diagnostics: () => call<Diagnostics>('GET', '/api/diagnostics'),
  verifyProject: (id: string) => call<ProjectVerifyResult>('GET', `/api/runs/${id}/verify-project`),
  compareRuns: (a: string, b: string) =>
    call<RunCompareResult>('GET', `/api/runs/compare?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`),
  pipelinePresets: () => call<PipelinePresetSummary[]>('GET', '/api/pipeline/presets'),
  pipelinePreset: (id: string) =>
    call<{ id: string; name: string; description: string; pipeline: Pipeline }>('GET', `/api/pipeline/presets/${encodeURIComponent(id)}`),
  runDiagnosis: (id: string) => call<RunDiagnosis>('GET', `/api/runs/${id}/diagnosis`),
  runMeta: (id: string) => call<RunMeta>('GET', `/api/runs/${id}/meta`),
  saveRunMeta: (id: string, meta: Partial<RunMeta>) => call<RunMeta>('PUT', `/api/runs/${id}/meta`, meta),
  estimateRun: (engine: string, maxSteps: number, enabledStages: number) =>
    call<RunEstimate>('GET', `/api/estimate?engine=${encodeURIComponent(engine)}&max_steps=${maxSteps}&enabled_stages=${enabledStages}`),
};
