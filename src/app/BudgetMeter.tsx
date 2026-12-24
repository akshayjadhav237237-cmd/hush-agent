import React from 'react';
import type { AuditEvent, Status } from './api';
import { computeBudgetUsage } from './statusModel';
import { Card } from './ui';

const pct = (ratio: number | null): string => {
  if (ratio === null) return '0%';
  return `${Math.min(100, Math.round(ratio * 100))}%`;
};

const barTone = (ratio: number | null, exceeded: boolean): string => {
  if (exceeded || (ratio !== null && ratio >= 1)) return 'bg-danger';
  if (ratio !== null && ratio >= 0.8) return 'bg-warning';
  return 'bg-accent';
};

export const BudgetMeter: React.FC<{
  events: AuditEvent[];
  maxCalls?: number;
  status: Status | null;
}> = ({ events, maxCalls, status }) => {
  const usage = computeBudgetUsage(events, maxCalls, status);

  return (
    <Card
      title="Budget"
      right={
        usage.exceeded ? (
          <span className="rounded-full border border-danger/50 bg-danger/10 px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-danger">
            budget_exceeded · exit 9
          </span>
        ) : usage.warning ? (
          <span className="rounded-full border border-warning/50 bg-warning/10 px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-wider text-warning">
            80%+ used
          </span>
        ) : null
      }
    >
      <div className="space-y-4">
        <div>
          <div className="flex items-baseline justify-between gap-2 text-sm">
            <span className="text-text-muted">Model calls</span>
            <span className="font-mono text-xs text-text">
              {usage.calls.toLocaleString()}
              {usage.callLimit > 0 ? ` / ${usage.callLimit.toLocaleString()}` : ''}
            </span>
          </div>
          {usage.callLimit > 0 ? (
            <div className="mt-1.5">
              <div
                className="h-2 w-full overflow-hidden rounded-full bg-surface-2"
                role="progressbar"
                aria-label="Model calls used"
                aria-valuenow={usage.calls}
                aria-valuemin={0}
                aria-valuemax={usage.callLimit}
              >
                <div
                  className={`h-full rounded-full transition-all ${barTone(usage.callRatio, usage.exceeded)}`}
                  style={{ width: pct(usage.callRatio) }}
                />
              </div>
              <p className="mt-1 font-mono text-[11px] text-text-muted">
                {pct(usage.callRatio)} of call limit
              </p>
            </div>
          ) : (
            <p className="mt-1 text-xs text-text-muted">No call cap set. Change it in Settings.</p>
          )}
        </div>

        <div className="border-t border-border pt-3">
          <div className="flex items-baseline justify-between gap-2 text-sm">
            <span className="text-text-muted">Tokens</span>
            <span className="font-mono text-xs text-text">
              {usage.tokensTotal.toLocaleString()}
              {usage.tokenLimit > 0 ? ` / ${usage.tokenLimit.toLocaleString()}` : ''}
            </span>
          </div>
          <p className="mt-0.5 font-mono text-[11px] text-text-muted">
            {usage.tokensIn.toLocaleString()} in · {usage.tokensOut.toLocaleString()} out
          </p>
          {usage.tokenLimit > 0 && (
            <div className="mt-1.5">
              <div
                className="h-2 w-full overflow-hidden rounded-full bg-surface-2"
                role="progressbar"
                aria-label="Tokens used"
                aria-valuenow={usage.tokensTotal}
                aria-valuemin={0}
                aria-valuemax={usage.tokenLimit}
              >
                <div
                  className={`h-full rounded-full transition-all ${barTone(usage.tokenRatio, usage.exceeded)}`}
                  style={{ width: pct(usage.tokenRatio) }}
                />
              </div>
              <p className="mt-1 font-mono text-[11px] text-text-muted">
                {pct(usage.tokenRatio)} of token limit
              </p>
            </div>
          )}
        </div>

        {usage.exceeded && (
          <p role="alert" className="rounded-2xl border border-danger/40 bg-danger/5 px-3 py-2 text-xs text-danger">
            {usage.exceededReason || 'Run stopped because a usage limit was reached (exit code 9 / budget_exceeded).'}
          </p>
        )}

        {usage.warning && (
          <p role="status" className="rounded-2xl border border-warning/40 bg-warning/5 px-3 py-2 text-xs text-warning">
            {usage.warningMessage || 'Usage has passed 80% of the configured limit.'}
          </p>
        )}
      </div>
    </Card>
  );
};
