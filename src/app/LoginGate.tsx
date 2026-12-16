import React, { useState } from 'react';
import { api } from './api';
import { Button, Field, Notice, PageHead, inputCls } from './ui';

/** Shown instead of the dashboard when the server needs an access token (HUSH_ACCESS_TOKEN) and you are not signed in. */
export const LoginGate: React.FC<{ onSignedIn: () => void }> = ({ onSignedIn }) => {
  const [token, setToken] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-6 py-16 text-text">
      <PageHead
        eyebrow="SIGN IN"
        plain="This panel is "
        italic="private."
        sub="Enter the access token that was set when this Hush server was started (HUSH_ACCESS_TOKEN)."
      />
      <form
        className="space-y-4"
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          setErr(null);
          try {
            await api.login(token.trim());
            setToken('');
            onSignedIn();
          } catch (er) {
            setErr((er as Error).message);
          }
          setBusy(false);
        }}
      >
        <Field label="Access token" hint="It is exchanged for a private cookie that expires in 12 hours. It is never stored in this page.">
          <input
            className={inputCls}
            type="password"
            name="token"
            autoComplete="current-password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            autoFocus
            required
          />
        </Field>
        {err && <Notice tone="error">{err}</Notice>}
        <Button tone="primary" type="submit" disabled={busy || token.trim() === ''}>
          {busy ? 'Checking…' : 'Sign in'}
        </Button>
      </form>
    </main>
  );
};
