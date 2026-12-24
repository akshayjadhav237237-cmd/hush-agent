import React, { useEffect, useState } from 'react';
import { api, type Settings } from './api';
import { Button, Card, Field, Notice, Toggle, inputCls } from './ui';

type SettingsResponse = Awaited<ReturnType<typeof api.settings>> & {
  max_steps_limit?: number;
};

const SECRET_LABELS: Record<string, string> = {
  GEMINI_API_KEY: 'Gemini API key (Gemma provider)',
  OPENAI_API_KEY: 'OpenAI API key (OpenAI provider)',
  NTFY_TOPIC: 'ntfy topic for phone alerts (use a long random name)',
};

const Row: React.FC<{ label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void }> = ({ label, hint, checked, onChange }) => (
  <div className="flex items-center justify-between gap-4 py-2">
    <div>
      <div className="text-sm">{label}</div>
      {hint && <div className="text-xs text-text-muted">{hint}</div>}
    </div>
    <Toggle checked={checked} onChange={onChange} label={label} />
  </div>
);

export const SettingsView: React.FC<{ locked: boolean }> = ({ locked }) => {
  const [s, setS] = useState<Settings | null>(null);
  const [maxStepsLimit, setMaxStepsLimit] = useState<number | undefined>(undefined);
  const [have, setHave] = useState<Record<string, boolean>>({});
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);
  const [importMsg, setImportMsg] = useState<{ tone: 'ok' | 'error'; text: string } | null>(null);
  const [importing, setImporting] = useState(false);
  const [doctor, setDoctor] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.settings().then((r) => {
      const res = r as SettingsResponse;
      setS(res.settings);
      setHave(res.secrets);
      if (typeof res.max_steps_limit === 'number' && Number.isFinite(res.max_steps_limit)) {
        setMaxStepsLimit(res.max_steps_limit);
      }
    }).catch((e: Error) => setMsg({ tone: 'error', text: e.message }));
  }, []);

  if (!s) return <p className="text-text-muted">{msg ? msg.text : 'Loading…'}</p>;
  const set = <K extends keyof Settings>(k: K, v: Settings[K]) => setS({ ...s, [k]: v });

  const save = async () => {
    try {
      const r = await api.saveSettings(s);
      setS(r.settings);
      const entries = Object.fromEntries(Object.entries(draft).filter(([, v]) => v.trim()));
      if (Object.keys(entries).length) setHave(await api.saveSecrets(entries));
      setDraft({});
      setMsg({ tone: 'ok', text: 'Settings saved.' });
    } catch (e) {
      setMsg({ tone: 'error', text: (e as Error).message });
    }
  };

  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <div className="space-y-5">
        {locked && <Notice tone="error">A run is in progress. Changes apply to the next run.</Notice>}
        <Card title="Mode">
          <div className="mb-3">
            <Field
              label="Engine"
              hint={
                s.engine === 'api'
                  ? 'API only: builds in its own folder with your Gemini key. No browser or Antigravity needed.'
                  : 'Desktop: uses your browser for Claude and Gemini, and Antigravity to build files.'
              }
            >
              <select
                className={`${inputCls} min-h-11`}
                value={s.engine}
                onChange={(e) => set('engine', e.target.value as Settings['engine'])}
              >
                <option value="desktop">Desktop (browser and Antigravity)</option>
                <option value="api">API only (Gemini key)</option>
              </select>
            </Field>
          </div>
          <Row label="Demo mode" hint="Simulated desktop. Safe to try; real model calls still need an API key." checked={s.demo} onChange={(v) => set('demo', v)} />
          <Row label="Background mode" hint="Real runs only. Claude and Gemini work in a hidden browser and Antigravity is minimized, so you can keep using your computer. Run the login once first." checked={s.background} onChange={(v) => set('background', v)} />
          <Row label="Plan only (dry run)" hint="Produce the plan without touching the desktop." checked={s.plan_only} onChange={(v) => set('plan_only', v)} />
          <Row label="Use my custom pipeline" hint="Off = the built-in playbook order." checked={s.use_pipeline} onChange={(v) => set('use_pipeline', v)} />
          <Row label="Log raw text in audit" hint="Off keeps pasted text out of logs (hash and length only)." checked={s.log_text} onChange={(v) => set('log_text', v)} />
          {s.demo && (
            <div className="mt-3 space-y-3">
              <Row label="Simulate a usage limit" checked={s.demo_limit} onChange={(v) => set('demo_limit', v)} />
              <Field label="Auto-answer for demo questions" hint="Leave empty to be asked in the Run tab.">
                <input className={inputCls} value={s.demo_answer} onChange={(e) => set('demo_answer', e.target.value)} />
              </Field>
            </div>
          )}
        </Card>
        <Card title="Model">
          <div className="space-y-3">
            <Field label="Provider">
              <select className={inputCls} value={s.provider} onChange={(e) => set('provider', e.target.value as Settings['provider'])}>
                <option value="gemma">Gemini API (Gemini 3.5 Flash-Lite, Gemma 4 as fallback)</option>
                <option value="openai">OpenAI</option>
              </select>
            </Field>
            <Field label="Model override" hint="Empty = provider default.">
              <input className={inputCls} value={s.model} onChange={(e) => set('model', e.target.value)} placeholder="gemini-3.5-flash-lite" />
            </Field>
            <Field label={`Step limit: ${s.max_steps}`} hint="Hard ceiling on loop steps before Hush stops.">
              <input type="range" min={5} max={maxStepsLimit ?? 200} value={s.max_steps} onChange={(e) => set('max_steps', Number(e.target.value))} className="w-full accent-accent" />
            </Field>
          </div>
        </Card>
        <Card title="While it runs">
          <Row
            label="Show the cursor and control window"
            hint="Real desktop runs on Windows: a pink cursor shows each click, and a small window lets you pause, stop or answer."
            checked={s.show_overlay ?? true}
            onChange={(v) => set('show_overlay', v)}
          />
          <Row
            label="Privacy shield"
            hint="Blur everything except the window being worked in before a screenshot goes to the model."
            checked={Boolean(s.privacy_shield)}
            onChange={(v) => set('privacy_shield', v)}
          />
          <div className="mt-3">
            <Field
              label="Model-call limit"
              hint="Stop cleanly after this many model calls in one run, so a free quota is never overrun. 0 means no limit."
            >
              <input
                type="number"
                inputMode="numeric"
                min={0}
                max={100000}
                step={10}
                className={inputCls}
                value={s.max_calls ?? 0}
                onChange={(e) => set('max_calls', Math.max(0, Math.min(100000, Math.floor(Number(e.target.value) || 0))))}
              />
            </Field>
          </div>
        </Card>
        <Card title="Browser">
          <div className="space-y-3">
            <Field label="Browser" hint="Chromium-based browser used for Claude and Gemini.">
              <select
                className={`${inputCls} min-h-11`}
                value={s.browser ?? 'chrome'}
                onChange={(e) => set('browser', e.target.value as Settings['browser'])}
              >
                <option value="chrome">Google Chrome (default)</option>
                <option value="brave">Brave</option>
                <option value="edge">Microsoft Edge</option>
                <option value="chromium">Chromium</option>
                <option value="auto">Auto (Brave, Chrome, Edge, Chromium)</option>
              </select>
            </Field>
            <Field label="Browser executable path (optional)" hint="Leave empty to auto-detect from standard install folders or PATH.">
              <input
                className={`${inputCls} min-h-11`}
                value={s.browser_path ?? ''}
                onChange={(e) => set('browser_path', e.target.value)}
                placeholder="C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"
              />
            </Field>
            <Row
              label="Auto-import login on first run"
              hint="If Hush's own profile is empty, copy Claude/Gemini session files locally once."
              checked={Boolean(s.import_profile)}
              onChange={(v) => set('import_profile', v)}
            />
            <div className="pt-1">
              <Button
                disabled={locked || importing}
                onClick={async () => {
                  setImporting(true);
                  setImportMsg(null);
                  try {
                    // Save only browser fields so unrelated unsaved draft settings are not clobbered or persisted early.
                    const current = (await api.settings()).settings;
                    const saved = await api.saveSettings({
                      ...current,
                      browser: s.browser,
                      browser_path: s.browser_path,
                    });
                    const res = await api.importProfile(saved.settings.browser, saved.settings.browser_path);
                    setImportMsg({ tone: res.ok ? 'ok' : 'error', text: res.detail });
                  } catch (e) {
                    setImportMsg({ tone: 'error', text: (e as Error).message });
                  }
                  setImporting(false);
                }}
              >
                {importing ? 'Importing…' : 'Import my browser login'}
              </Button>
              <p className="mt-2 text-xs text-text-muted">
                Creates an isolated Hush copy on your disk and never touches passwords or your everyday browser. Everything stays on this computer and is never uploaded.
              </p>
              {importMsg && <div className="mt-2"><Notice tone={importMsg.tone}>{importMsg.text}</Notice></div>}
            </div>
          </div>
        </Card>
      </div>
      <div className="space-y-5">
        <Card title="Credentials">
          <p className="mb-3 text-xs text-text-muted">Held in the server's memory only and passed to runs. Never written to disk or returned by the API; re-enter after restarting the server (or set environment variables instead).</p>
          <div className="space-y-3">
            {Object.entries(SECRET_LABELS).map(([k, label]) => (
              <Field key={k} label={label} hint={have[k] ? 'Configured' : 'not set'}>
                <input type="password" autoComplete="off" className={inputCls} value={draft[k] ?? ''} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} placeholder={have[k] ? '••••••••  (type to replace)' : ''} />
              </Field>
            ))}
          </div>
        </Card>
        <Card title="Environment check">
          <Button
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              try {
                setDoctor((await api.doctor()).output);
              } catch (e) {
                setDoctor((e as Error).message);
              }
              setBusy(false);
            }}
          >
            {busy ? 'Checking…' : 'Run doctor'}
          </Button>
          {doctor && <pre className="mt-3 max-h-72 overflow-auto whitespace-pre-wrap font-mono text-xs text-text-muted">{doctor}</pre>}
        </Card>
        <div className="flex items-center gap-3">
          <Button tone="primary" onClick={save}>Save settings</Button>
          {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
        </div>
      </div>
    </div>
  );
};
