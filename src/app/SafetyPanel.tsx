import React, { useEffect, useMemo, useState } from 'react';
import { api, type AuditEvent, type SafetyInfo } from './api';
import { eventDetail, eventLabel, eventTone, type Tone } from './hooks';
import { Card, Notice } from './ui';

const MAX_SHOWN = 500;

const TONE_DOT: Record<Tone, string> = {
  accent: 'bg-accent',
  warn: 'bg-warning',
  danger: 'bg-danger',
  muted: 'bg-grey',
};

function formatTime(ts: string): string {
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return d.toISOString().replace('T', ' ').slice(0, 19) + 'Z';
}

function hashSnippet(prev?: string): string {
  if (!prev) return '—';
  return prev.slice(0, 12);
}

export type VerifyState =
  | { status: 'idle' }
  | { status: 'checking' }
  | { status: 'verified'; events: number }
  | { status: 'broken'; events: number; error: string }
  | { status: 'error'; error: string };

export const VerifyStatusBanner: React.FC<{ state: VerifyState }> = ({ state }) => {
  if (state.status === 'idle') return null;
  if (state.status === 'checking') {
    return (
      <p role="status" className="mb-3 rounded-2xl border border-border-subtle bg-surface-2 px-4 py-2.5 text-sm text-text-muted">
        Checking audit hash chain…
      </p>
    );
  }
  if (state.status === 'verified') {
    return (
      <div className="mb-3">
        <Notice tone="ok">
          Hash chain verified. {state.events} {state.events === 1 ? 'event' : 'events'} intact.
        </Notice>
      </div>
    );
  }
  if (state.status === 'broken') {
    return (
      <div className="mb-3">
        <Notice tone="error">
          Hash chain broken after {state.events} {state.events === 1 ? 'event' : 'events'}: {state.error}
        </Notice>
      </div>
    );
  }
  return (
    <div className="mb-3">
      <Notice tone="error">Could not verify hash chain: {state.error}</Notice>
    </div>
  );
};

export const SafetySummaryCard: React.FC<{ refreshKey?: unknown }> = ({ refreshKey }) => {
  const [info, setInfo] = useState<SafetyInfo | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api
      .safety()
      .then((data) => {
        if (!cancelled) {
          setInfo(data);
          setErr(null);
        }
      })
      .catch((e: Error) => {
        if (!cancelled) setErr(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [refreshKey]);

  return (
    <Card title="Safety overview">
      {err && <Notice tone="error">Could not load safety settings: {err}</Notice>}
      {!info && !err && <p className="text-sm text-text-muted">Loading safety details…</p>}
      {info && (
        <div className="space-y-5">
          <div>
            <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="text-sm font-medium text-text">Command allowlist</h3>
              <span className="font-mono text-xs text-text-muted">
                {info.allowlist.length} binaries
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {info.allowlist.map((cmd) => (
                <code
                  key={cmd}
                  className="rounded-lg border border-border-subtle bg-surface-2 px-2.5 py-1 font-mono text-xs text-text"
                >
                  {cmd}
                </code>
              ))}
            </div>
            <p className="mt-2.5 rounded-2xl border border-warning/40 bg-surface-2 px-3.5 py-2 text-xs leading-relaxed text-text-muted">
              <span className="font-medium text-warning">Guardrail, not an OS sandbox.</span>{' '}
              Allowed interpreters such as <code className="font-mono text-text">python</code> and{' '}
              <code className="font-mono text-text">node</code> run code with your user privileges
              inside the project folder.
            </p>
            <div className="mt-2.5 grid gap-2 text-xs text-text-muted sm:grid-cols-2">
              <div>
                <span className="text-text">Blocked git subcommands:</span>{' '}
                <span className="font-mono">{info.blocked_git_subcommands.join(', ')}</span>
              </div>
              <div>
                <span className="text-text">Blocked path names:</span>{' '}
                <span className="font-mono">{info.blocked_path_names.join(', ')}</span>
              </div>
            </div>
          </div>

          <div className="border-t border-border-subtle pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-medium text-text">Privacy shield</h3>
                <p className="text-xs text-text-muted">
                  Blurs screenshots outside the active window and kept titles.
                </p>
              </div>
              <span
                className={`rounded-full border px-3 py-1 font-mono text-xs uppercase tracking-wider ${
                  info.privacy_shield.enabled
                    ? 'border-accent/40 bg-surface-2 text-accent'
                    : 'border-border-subtle bg-surface-2 text-text-muted'
                }`}
              >
                {info.privacy_shield.enabled ? 'on' : 'off'}
              </span>
            </div>
            <p className="mt-2 text-xs text-text-muted">
              Kept window titles:{' '}
              <span className="font-mono text-text">
                {info.privacy_shield.keep_words.length > 0
                  ? info.privacy_shield.keep_words.join(', ')
                  : '(none)'}
              </span>
              . Override with env var{' '}
              <code className="font-mono text-text">{info.privacy_shield.keep_env}</code> (default:{' '}
              <span className="font-mono">{info.privacy_shield.default_keep_words.join(', ')}</span>
              ).
              {info.privacy_shield.env_enabled && !info.privacy_shield.setting && (
                <span> Turned on via <code className="font-mono text-text">HUSH_PRIVACY_SHIELD</code>.</span>
              )}
            </p>
          </div>

          <div className="border-t border-border-subtle pt-4 text-xs text-text-muted">
            <span className="font-medium text-text">Audit text logging:</span>{' '}
            {info.log_text
              ? 'Raw pasted text is included in audit entries.'
              : 'Off. Pasted text is redacted (hash and length only).'}
          </div>
        </div>
      )}
    </Card>
  );
};

export const AuditLogViewer: React.FC<{ events: AuditEvent[] }> = ({ events }) => {
  const [filter, setFilter] = useState<string>('all');

  const eventCounts = useMemo(() => {
    const counts = new Map<string, number>();
    for (const e of events) {
      counts.set(e.event, (counts.get(e.event) ?? 0) + 1);
    }
    return Array.from(counts.entries()).sort(([a], [b]) => a.localeCompare(b));
  }, [events]);

  useEffect(() => {
    if (filter !== 'all' && !eventCounts.some(([name]) => name === filter)) {
      setFilter('all');
    }
  }, [eventCounts, filter]);

  const filtered = useMemo(
    () => (filter === 'all' ? events : events.filter((e) => e.event === filter)),
    [events, filter],
  );
  const shown = filtered.slice(-MAX_SHOWN);

  return (
    <div className="mt-4 border-t border-border-subtle pt-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-medium text-text">Audit log</h3>
          <span className="font-mono text-xs text-text-muted">
            {filtered.length}
            {filtered.length !== events.length ? ` of ${events.length}` : ''} events
          </span>
        </div>
        <label className="flex items-center gap-2 text-xs text-text-muted">
          <span>Filter</span>
          <select
            aria-label="Filter audit events by type"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            className="rounded-xl border border-border bg-bg px-2.5 py-1.5 text-xs text-text focus:border-accent focus:outline-none"
          >
            <option value="all">All types ({events.length})</option>
            {eventCounts.map(([name, count]) => (
              <option key={name} value={name}>
                {eventLabel(name)} ({count})
              </option>
            ))}
          </select>
        </label>
      </div>

      {shown.length === 0 ? (
        <p className="text-sm text-text-muted">No matching audit entries.</p>
      ) : (
        <div className="max-h-[26rem] overflow-auto rounded-2xl border border-border-subtle">
          <table className="w-full min-w-[38rem] border-collapse text-left text-xs">
            <thead className="sticky top-0 bg-surface-2 text-text-muted">
              <tr>
                <th className="px-3 py-2 font-mono font-medium">Seq</th>
                <th className="px-3 py-2 font-mono font-medium">Timestamp</th>
                <th className="px-3 py-2 font-mono font-medium">Action</th>
                <th className="px-3 py-2 font-mono font-medium">Summary</th>
                <th className="px-3 py-2 font-mono font-medium">Prev hash</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-subtle">
              {shown.map((e) => (
                <tr key={e.seq} className="align-top hover:bg-surface-2/60">
                  <td className="whitespace-nowrap px-3 py-2 font-mono text-text-muted">#{e.seq}</td>
                  <td className="whitespace-nowrap px-3 py-2 font-mono text-text-muted">
                    <div>{formatTime(e.ts)}</div>
                    <div className="text-[11px] opacity-75">+{e.t.toFixed(1)}s</div>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2">
                    <div className="flex items-center gap-1.5 font-medium text-text">
                      <span
                        className={`inline-block h-1.5 w-1.5 shrink-0 rounded-full ${TONE_DOT[eventTone(e.event)]}`}
                        aria-hidden="true"
                      />
                      {eventLabel(e.event)}
                    </div>
                    <div className="font-mono text-[11px] text-text-muted">{e.event}</div>
                  </td>
                  <td className="max-w-md break-words px-3 py-2 text-text-muted">
                    {eventDetail(e) || '—'}
                  </td>
                  <td
                    className="whitespace-nowrap px-3 py-2 font-mono text-text-muted"
                    title={e.prev ? `SHA-256 of previous line: ${e.prev}` : 'No hash link recorded'}
                  >
                    {hashSnippet(e.prev)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {filtered.length > MAX_SHOWN && (
        <p className="mt-2 text-xs text-text-muted">
          Showing the latest {MAX_SHOWN} of {filtered.length} matching entries.
        </p>
      )}
    </div>
  );
};
