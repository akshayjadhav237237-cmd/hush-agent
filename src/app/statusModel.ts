import type { AuditEvent, Status } from './api';

export type DashboardStateId =
  | 'offline'
  | 'waiting'
  | 'paused'
  | 'running'
  | 'budget'
  | 'finished'
  | 'stopped'
  | 'failed'
  | 'idle';

export type StatusTone = 'neutral' | 'accent' | 'warning' | 'danger';

export interface ResolvedStatus {
  id: DashboardStateId;
  label: string;
  detail: string;
  tone: StatusTone;
  pulse: boolean;
  budgetExceeded: boolean;
}

export const EXIT_CODE_BUDGET = 9;

export function hasBudgetExceeded(status: Status | null, events: AuditEvent[] = []): boolean {
  if (!status) return false;
  if (status.state === 'budget_exceeded' || status.exit_code === EXIT_CODE_BUDGET) return true;
  if (status.state === 'running' || status.state === 'idle') return false;
  return events.some((e) => e.event === 'budget_exceeded');
}

export function resolveStatus(
  status: Status | null,
  offline: boolean,
  events: AuditEvent[] = []
): ResolvedStatus {
  if (offline) {
    return {
      id: 'offline',
      label: 'Offline',
      detail: 'Cannot reach the local Hush server.',
      tone: 'danger',
      pulse: false,
      budgetExceeded: false,
    };
  }

  if (!status) {
    return {
      id: 'idle',
      label: 'Connecting',
      detail: 'Checking server status.',
      tone: 'neutral',
      pulse: false,
      budgetExceeded: false,
    };
  }

  const budgetHit = hasBudgetExceeded(status, events);

  if (status.state === 'running') {
    if (status.question) {
      return {
        id: 'waiting',
        label: 'Waiting for you',
        detail: 'Reply below to let Hush continue.',
        tone: 'warning',
        pulse: true,
        budgetExceeded: false,
      };
    }
    if (status.paused) {
      return {
        id: 'paused',
        label: 'Paused',
        detail: 'Resume when you are ready (Ctrl+Alt+P).',
        tone: 'warning',
        pulse: false,
        budgetExceeded: false,
      };
    }
    return {
      id: 'running',
      label: 'Running',
      detail: status.pipeline_phase ? `Stage: ${status.pipeline_phase}` : 'Working through the task.',
      tone: 'accent',
      pulse: true,
      budgetExceeded: false,
    };
  }

  if (budgetHit) {
    return {
      id: 'budget',
      label: 'Budget hit',
      detail: 'Stopped at the usage limit (exit code 9 / budget_exceeded).',
      tone: 'danger',
      pulse: false,
      budgetExceeded: true,
    };
  }

  switch (status.state) {
    case 'finished':
      return {
        id: 'finished',
        label: 'Finished',
        detail: 'Run completed. Check the report and files below.',
        tone: 'accent',
        pulse: false,
        budgetExceeded: false,
      };
    case 'stopped':
      return {
        id: 'stopped',
        label: 'Stopped',
        detail: 'Stopped by you.',
        tone: 'neutral',
        pulse: false,
        budgetExceeded: false,
      };
    case 'killed':
      return {
        id: 'stopped',
        label: 'Stopped',
        detail: 'Emergency stop triggered (Ctrl+Alt+K).',
        tone: 'danger',
        pulse: false,
        budgetExceeded: false,
      };
    case 'failsafe':
      return {
        id: 'stopped',
        label: 'Stopped',
        detail: 'Mouse failsafe triggered in the top-left corner.',
        tone: 'danger',
        pulse: false,
        budgetExceeded: false,
      };
    case 'max_steps':
      return {
        id: 'stopped',
        label: 'Stopped',
        detail: 'Reached the configured step limit.',
        tone: 'warning',
        pulse: false,
        budgetExceeded: false,
      };
    case 'error':
      return {
        id: 'failed',
        label: 'Failed',
        detail: status.exit_code !== null ? `Exited with code ${status.exit_code}.` : 'Stopped with an error.',
        tone: 'danger',
        pulse: false,
        budgetExceeded: false,
      };
    case 'idle':
    default:
      return {
        id: 'idle',
        label: 'Idle',
        detail: 'Ready for a new run.',
        tone: 'neutral',
        pulse: false,
        budgetExceeded: false,
      };
  }
}

export interface BudgetUsage {
  calls: number;
  callLimit: number;
  tokensIn: number;
  tokensOut: number;
  tokensTotal: number;
  tokenLimit: number;
  callRatio: number | null;
  tokenRatio: number | null;
  warning: boolean;
  exceeded: boolean;
  warningMessage: string | null;
  exceededReason: string | null;
}

const asPositiveInt = (v: unknown): number =>
  typeof v === 'number' && Number.isFinite(v) && v > 0 ? Math.floor(v) : 0;

export function computeBudgetUsage(
  events: AuditEvent[],
  maxCalls: number | undefined,
  status: Status | null
): BudgetUsage {
  let calls = 0;
  let tokensIn = 0;
  let tokensOut = 0;
  let eventTokenLimit = 0;
  let warningMessage: string | null = null;
  let exceededReason: string | null = null;

  for (const e of events) {
    const f = e.fields;
    if (e.event === 'model_text') {
      calls += 1;
      tokensIn += asPositiveInt(f.prompt_tokens);
      tokensOut += asPositiveInt(f.completion_tokens);
    } else if (e.event === 'budget_warning') {
      if (typeof f.message === 'string' && f.message.trim()) {
        warningMessage = f.message.trim();
      }
      if (typeof f.token_limit === 'number' && f.token_limit > 0) {
        eventTokenLimit = Math.floor(f.token_limit);
      }
    } else if (e.event === 'budget_exceeded') {
      if (typeof f.reason === 'string' && f.reason.trim()) {
        exceededReason = f.reason.trim();
      }
      if (typeof f.token_limit === 'number' && f.token_limit > 0) {
        eventTokenLimit = Math.floor(f.token_limit);
      }
    }
  }

  const callLimit = maxCalls && maxCalls > 0 ? Math.floor(maxCalls) : 0;
  const tokensTotal = tokensIn + tokensOut;
  const callRatio = callLimit > 0 ? calls / callLimit : null;
  const tokenRatio = eventTokenLimit > 0 ? tokensTotal / eventTokenLimit : null;
  const statusBudgetHit = hasBudgetExceeded(status, events);

  const exceeded =
    statusBudgetHit ||
    (callRatio !== null && callRatio >= 1) ||
    (tokenRatio !== null && tokenRatio >= 1);

  const warning =
    !exceeded &&
    (Boolean(warningMessage) ||
      (callRatio !== null && callRatio >= 0.8) ||
      (tokenRatio !== null && tokenRatio >= 0.8));

  return {
    calls,
    callLimit,
    tokensIn,
    tokensOut,
    tokensTotal,
    tokenLimit: eventTokenLimit,
    callRatio,
    tokenRatio,
    warning,
    exceeded,
    warningMessage,
    exceededReason,
  };
}
