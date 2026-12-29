import React, { useEffect, useState } from 'react';
import { Card } from './ui';
import { formatDay, formatMoney, formatNumber } from './format';

interface UsageDay {
  date: string;
  calls: number;
  prompt_tokens: number;
  completion_tokens: number;
  tokens: number;
}

interface UsageReport {
  today: UsageDay & {
    call_limit: number | null;
    token_limit: number | null;
    call_pct: number | null;
    token_pct: number | null;
    status: 'ok' | 'warn' | 'exceeded';
  };
  run_limits: { calls: number | null; tokens: number | null };
  prices: { in_per_m: number | null; out_per_m: number | null };
  estimated_cost_today: number | null;
  days: UsageDay[];
  totals: { calls: number; prompt_tokens: number; completion_tokens: number; tokens: number };
}

const barColor = (status: UsageReport['today']['status']): string =>
  status === 'exceeded' ? 'bg-danger' : status === 'warn' ? 'bg-warning' : 'bg-accent';

const QuotaMeter: React.FC<{
  label: string;
  used: number;
  limit: number | null;
  pct: number | null;
  detail: string;
}> = ({ label, used, limit, pct, detail }) => {
  const state: UsageReport['today']['status'] =
    limit === null ? 'ok' : used >= limit ? 'exceeded' : used >= limit * 0.8 ? 'warn' : 'ok';
  const fillWidth = pct === null ? 0 : Math.max(0, Math.min(100, pct));

  return (
    <div className="rounded-2xl border border-border-subtle p-4">
      <div className="flex items-baseline justify-between gap-2">
        <div className="section-label !text-[10px]">{label}</div>
        {limit !== null && (
          <span
            className={`font-mono text-[11px] ${
              state === 'exceeded' ? 'text-danger' : state === 'warn' ? 'text-warning' : 'text-text-muted'
            }`}
          >
            {Math.round(pct ?? 0)}%
          </span>
        )}
      </div>
      <div className="mt-2 font-display text-2xl font-bold tracking-tight">
        {formatNumber(used)}
        {limit !== null && (
          <span className="ml-1.5 text-sm font-normal text-text-muted">/ {formatNumber(limit)}</span>
        )}
      </div>
      {limit !== null ? (
        <div
          role="progressbar"
          aria-label={label}
          aria-valuemin={0}
          aria-valuemax={limit}
          aria-valuenow={Math.min(used, limit)}
          className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-surface-2"
        >
          <div
            className={`h-full rounded-full transition-all ${barColor(state)}`}
            style={{ width: `${fillWidth}%` }}
          />
        </div>
      ) : (
        <div className="mt-1 text-xs text-text-muted">{detail}</div>
      )}
    </div>
  );
};

/** Daily quota usage and 7-day token ledger from ``usage_daily.json``. */
export const UsageCard: React.FC<{ refreshKey: unknown }> = ({ refreshKey }) => {
  const [data, setData] = useState<UsageReport | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    fetch('/api/usage', { credentials: 'same-origin' })
      .then(async (res) => {
        if (!res.ok) {
          throw new Error(res.status === 401 ? 'Sign in to view daily usage.' : `HTTP ${res.status}`);
        }
        return (await res.json()) as UsageReport;
      })
      .then((d) => {
        if (alive) {
          setData(d);
          setErr(null);
        }
      })
      .catch((e: Error) => {
        if (alive) setErr(e.message);
      });
    return () => {
      alive = false;
    };
  }, [refreshKey]);

  if (err) return <Card title="Daily quota"><p className="text-sm text-text-muted">Could not load daily usage: {err}</p></Card>;
  if (!data) return <Card title="Daily quota"><p className="text-sm text-text-muted">Loading…</p></Card>;

  const { today, days, totals, run_limits, estimated_cost_today } = data;
  const peak = Math.max(1, ...days.map((d) => d.tokens));
  const summary = days.map((d) => `${formatDay(d.date)}: ${formatNumber(d.tokens)} tokens`).join(', ');
  const badge =
    today.status === 'exceeded'
      ? { text: 'Daily limit reached', cls: 'text-danger border-danger/40' }
      : today.status === 'warn'
        ? { text: 'Approaching limit', cls: 'text-warning border-warning/40' }
        : null;

  return (
    <Card
      title="Daily quota"
      right={
        badge && (
          <span className={`rounded-full border px-3 py-0.5 font-mono text-[11px] ${badge.cls}`}>
            {badge.text}
          </span>
        )
      }
    >
      {totals.calls === 0 && today.call_limit === null && today.token_limit === null ? (
        <p className="text-sm text-text-muted">
          No model calls recorded in the last {days.length} days. Set <code>HUSH_DAILY_CALL_LIMIT</code> or{' '}
          <code>HUSH_DAILY_TOKEN_LIMIT</code> to enforce a daily cap.
        </p>
      ) : (
        <div className="grid gap-5 lg:grid-cols-[1fr_1fr_1.2fr]">
          <QuotaMeter
            label="Calls today"
            used={today.calls}
            limit={today.call_limit}
            pct={today.call_pct}
            detail={
              run_limits.calls !== null
                ? `No daily cap · ${formatNumber(run_limits.calls)} per run`
                : 'No daily cap set'
            }
          />
          <QuotaMeter
            label="Tokens today"
            used={today.tokens}
            limit={today.token_limit}
            pct={today.token_pct}
            detail={
              estimated_cost_today !== null
                ? `About ${formatMoney(estimated_cost_today)} at your prices`
                : `${formatNumber(today.prompt_tokens)} in · ${formatNumber(today.completion_tokens)} out`
            }
          />
          <div>
            <div className="section-label mb-2">[ Tokens per day, last {days.length} days ]</div>
            <div role="img" aria-label={`Tokens per day: ${summary}`} className="flex h-20 items-end gap-1.5">
              {days.map((d) => (
                <div
                  key={d.date}
                  className="flex h-full flex-1 flex-col justify-end"
                  title={`${formatDay(d.date)}: ${formatNumber(d.tokens)} tokens, ${formatNumber(d.calls)} call${d.calls === 1 ? '' : 's'}`}
                >
                  <div
                    className={`w-full rounded-t ${d.tokens ? 'bg-accent' : 'bg-surface-2'}`}
                    style={{ height: d.tokens ? `${Math.max(8, (d.tokens / peak) * 100)}%` : '4px' }}
                  />
                </div>
              ))}
            </div>
            <div className="mt-1 flex justify-between text-[10px] text-text-muted" aria-hidden="true">
              <span>{formatDay(days[0].date)}</span>
              <span>{formatNumber(totals.tokens)} total · {formatNumber(totals.calls)} calls</span>
              <span>{formatDay(days[days.length - 1].date)}</span>
            </div>
          </div>
        </div>
      )}
    </Card>
  );
};
