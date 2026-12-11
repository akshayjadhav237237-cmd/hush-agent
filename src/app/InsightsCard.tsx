import React, { useEffect, useMemo, useState } from 'react';
import { api, type Insights } from './api';
import { Card, Field, inputCls } from './ui';
import { formatDay, formatDuration, formatMoney, formatNumber, formatPercent } from './format';
import { estimateCost, loadPricing, savePricing, type Pricing } from './pricing';

const Stat: React.FC<{ label: string; value: string; hint?: string }> = ({ label, value, hint }) => (
  <div className="rounded-2xl border border-border-subtle p-4">
    <div className="section-label !text-[10px]">{label}</div>
    <div className="mt-2 font-display text-2xl font-bold tracking-tight">{value}</div>
    {hint && <div className="mt-1 text-xs text-text-muted">{hint}</div>}
  </div>
);

/** Totals across past runs: how many, how often they finish, how long they take and what they cost in tokens. */
export const InsightsCard: React.FC<{ refreshKey: unknown }> = ({ refreshKey }) => {
  const [data, setData] = useState<Insights | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [pricing, setPricing] = useState<Pricing>(() => loadPricing());

  useEffect(() => {
    let alive = true;
    api
      .insights()
      .then((d) => alive && (setData(d), setErr(null)))
      .catch((e: Error) => alive && setErr(e.message));
    return () => {
      alive = false;
    };
  }, [refreshKey]);

  const cost = useMemo(() => (data ? estimateCost(data.tokens_in, data.tokens_out, pricing) : null), [data, pricing]);
  const peak = Math.max(1, ...(data?.activity.map((d) => d.runs) ?? [1]));

  if (err) return <Card title="Insights"><p className="text-sm text-text-muted">Could not load insights: {err}</p></Card>;
  if (!data) return <Card title="Insights"><p className="text-sm text-text-muted">Loading…</p></Card>;
  if (data.runs === 0) {
    return (
      <Card title="Insights">
        <p className="text-sm text-text-muted">Numbers about your runs will appear here after your first run.</p>
      </Card>
    );
  }

  const summary = data.activity.map((d) => `${formatDay(d.day)}: ${d.runs}`).join(', ');

  return (
    <Card title="Insights">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Runs" value={formatNumber(data.runs)} hint={data.demo_runs ? `${formatNumber(data.demo_runs)} were demos` : 'none were demos'} />
        <Stat
          label="Finished well"
          value={formatPercent(data.success_rate)}
          hint={data.finished_runs ? `${data.succeeded_runs} of ${data.finished_runs} real runs that ended` : 'no real run has ended yet'}
        />
        <Stat label="Time spent" value={formatDuration(data.total_seconds)} hint={`${formatDuration(data.avg_seconds_succeeded)} per successful run`} />
        <Stat label="Asked you" value={formatNumber(data.human_asks)} hint="times Hush needed a person" />
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-[1fr_20rem]">
        <div>
          <div className="section-label mb-2">[ Runs per day, last {data.activity.length} days ]</div>
          <div role="img" aria-label={`Runs per day: ${summary}`} className="flex h-24 items-end gap-1">
            {data.activity.map((d) => (
              <div key={d.day} className="flex h-full flex-1 flex-col justify-end" title={`${formatDay(d.day)}: ${d.runs} run${d.runs === 1 ? '' : 's'}, ${d.succeeded} finished well`}>
                <div
                  className={`w-full rounded-t ${d.runs ? 'bg-accent' : 'bg-surface-2'}`}
                  style={{ height: d.runs ? `${Math.max(8, (d.runs / peak) * 100)}%` : '4px' }}
                />
              </div>
            ))}
          </div>
          <div className="mt-1 flex justify-between text-[10px] text-text-muted" aria-hidden="true">
            <span>{formatDay(data.activity[0].day)}</span>
            <span>{formatDay(data.activity[data.activity.length - 1].day)}</span>
          </div>
        </div>

        <div className="rounded-2xl border border-border-subtle p-4">
          <div className="section-label !text-[10px]">Tokens used</div>
          <p className="mt-2 text-sm">
            <span className="font-medium">{formatNumber(data.tokens_in)}</span> in · <span className="font-medium">{formatNumber(data.tokens_out)}</span> out
          </p>
          <div className="mt-3 grid grid-cols-2 gap-2">
            <Field label="USD per 1M in">
              <input
                className={`${inputCls} !py-1.5`}
                inputMode="decimal"
                value={pricing.input}
                onChange={(e) => {
                  const next = { ...pricing, input: e.target.value };
                  setPricing(next);
                  savePricing(next);
                }}
                placeholder="your price"
              />
            </Field>
            <Field label="USD per 1M out">
              <input
                className={`${inputCls} !py-1.5`}
                inputMode="decimal"
                value={pricing.output}
                onChange={(e) => {
                  const next = { ...pricing, output: e.target.value };
                  setPricing(next);
                  savePricing(next);
                }}
                placeholder="your price"
              />
            </Field>
          </div>
          <p className="mt-2 text-xs text-text-muted">
            {cost === null
              ? 'Enter your model’s prices to see an estimate. Hush has no built-in prices; they change.'
              : `About ${formatMoney(cost)} at your prices. An estimate, not a bill.`}
          </p>
        </div>
      </div>
      {data.truncated && <p className="mt-3 text-xs text-text-muted">Showing the newest {data.runs} runs.</p>}
    </Card>
  );
};
