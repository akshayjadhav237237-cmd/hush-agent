import React, { useState } from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { SerifItalic } from '@/v2/ui/SerifItalic';
import { PillButton } from '@/v2/ui/PillButton';
import { GITHUB_URL } from '@/data/brand';

const EARLY_ACCESS = `${GITHUB_URL}/issues/new?template=early_access.yml`;

type SendState = 'idle' | 'sending' | 'done' | 'failed';

const inputClass =
  'w-full rounded-lg border border-[var(--v2-line)] bg-[var(--v2-bg)] px-4 py-3 font-body text-sm text-[var(--v2-headline)] placeholder:text-[var(--v2-muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--v2-accent)]';

const WaitlistForm: React.FC = () => {
  const [email, setEmail] = useState('');
  const [use, setUse] = useState('');
  const [trap, setTrap] = useState('');
  const [state, setState] = useState<SendState>('idle');

  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (state === 'sending') return;
    setState('sending');
    try {
      const res = await fetch('./api/waitlist', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: email.trim(), use: use.trim(), website: trap }),
      });
      setState(res.ok ? 'done' : 'failed');
    } catch {
      setState('failed');
    }
  };

  if (state === 'done') {
    return (
      <p
        role="status"
        className="mt-5 rounded-lg border border-[var(--v2-accent)]/35 bg-[var(--v2-accent-soft)] px-4 py-4 font-body text-sm text-[var(--v2-headline)]"
      >
        Saved. You will hear from us only if hosted plans open, and about nothing else.
      </p>
    );
  }

  return (
    <form onSubmit={submit} className="mt-5 space-y-4">
      <div>
        <label htmlFor="waitlist-email" className="mb-1.5 block font-mono text-[10px] uppercase tracking-[0.14em] text-[var(--v2-muted)]">
          Email address
        </label>
        <input
          id="waitlist-email"
          type="email"
          name="email"
          required
          maxLength={254}
          autoComplete="email"
          placeholder="you@example.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className={inputClass}
        />
      </div>

      <div>
        <label htmlFor="waitlist-use" className="mb-1.5 block font-mono text-[10px] uppercase tracking-[0.14em] text-[var(--v2-muted)]">
          What would you build? (optional)
        </label>
        <textarea
          id="waitlist-use"
          name="use"
          rows={3}
          maxLength={500}
          placeholder="An internal tool, a weekend app, client builds..."
          value={use}
          onChange={(e) => setUse(e.target.value)}
          className={`${inputClass} resize-y`}
        />
      </div>

      <div className="hidden" aria-hidden="true">
        <label>
          Leave this field empty
          <input type="text" name="website" tabIndex={-1} autoComplete="off" value={trap} onChange={(e) => setTrap(e.target.value)} />
        </label>
      </div>

      <div className="flex flex-wrap items-center gap-4">
        <PillButton type="submit" disabled={state === 'sending'}>
          {state === 'sending' ? 'Saving...' : 'Request early access'}
        </PillButton>
        <a
          href={EARLY_ACCESS}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-11 items-center sm:min-h-0 font-body text-sm text-[var(--v2-muted)] underline decoration-[var(--v2-line-strong)] underline-offset-4 hover:text-[var(--v2-headline)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)] rounded-xs"
        >
          or leave a public note on GitHub
        </a>
      </div>

      <p role="status" className="min-h-[1.25rem] font-body text-sm text-[var(--v2-muted)]">
        {state === 'failed' ? (
          <>
            That request could not be saved from this static page. Open an{' '}
            <a
              href={EARLY_ACCESS}
              target="_blank"
              rel="noopener noreferrer"
              className="text-[var(--v2-headline)] underline underline-offset-4"
            >
              early-access issue on GitHub
            </a>{' '}
            instead. Issues are public, so omit private details.
          </>
        ) : null}
      </p>

      <p className="font-body text-xs leading-relaxed text-[var(--v2-muted)]">
        Used only to contact you about early access. See the{' '}
        <a href="./privacy/" className="underline underline-offset-4 hover:text-[var(--v2-headline)]">
          privacy page
        </a>
        .
      </p>
    </form>
  );
};

export const Pricing: React.FC = () => (
  <div className="w-full border-b border-[var(--v2-line)] py-20 sm:py-28">
    <Container>
      <div className="mb-12 sm:mb-14 max-w-2xl">
        <Eyebrow label="Plans and costs" className="mb-4" />
        <h2 className="font-display text-4xl sm:text-5xl font-normal leading-[1.05] text-[var(--v2-headline)]">
          Free to run. <SerifItalic>Paid tiers later.</SerifItalic>
        </h2>
        <p className="mt-4 font-body text-base leading-relaxed text-[var(--v2-muted)]">
          Hush is Apache 2.0 licensed. You pay nothing to Hush today—only your own model API usage or existing tool subscriptions.{' '}
          <a href="./pricing/" className="underline underline-offset-4 hover:text-[var(--v2-headline)]">
            Read the full pricing note
          </a>
          .
        </p>
      </div>

      {/* Asymmetric layout: dominant Open source sheet + right column with planned tiers */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 items-start">
        {/* Dominant available-now band */}
        <div className="lg:col-span-7 rounded-[var(--v2-radius-card)] border border-[var(--v2-accent)]/40 bg-[var(--v2-card)] p-7 sm:p-9">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="font-display text-3xl font-normal text-[var(--v2-headline)]">Open source</h3>
            <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--v2-accent)]/35 bg-[var(--v2-accent-soft)] px-3 py-1 font-mono text-[10px] uppercase tracking-[0.14em] text-[var(--v2-accent)]">
              <span className="h-1.5 w-1.5 rounded-full bg-[var(--v2-accent)]" aria-hidden="true" />
              Available now
            </span>
          </div>

          <p className="mt-3 font-display text-5xl font-normal text-[var(--v2-headline)]">
            $0 <span className="font-body text-sm text-[var(--v2-muted)]">/ Apache 2.0 · plus your own API usage</span>
          </p>

          <p className="mt-4 max-w-lg font-body text-sm sm:text-base leading-relaxed text-[var(--v2-muted)]">
            Run Hush on your own computer. API-only mode works anywhere with Python 3.10+ or Docker; the desktop engine targets Windows 10 and 11.
          </p>

          <ul className="mt-6 grid grid-cols-1 sm:grid-cols-2 gap-3 border-t border-[var(--v2-line)] pt-6 font-body text-sm text-[var(--v2-text)]">
            {[
              'API engine and Windows desktop engine',
              'Dashboard, live view, reports, and replays',
              'SHA-256 hash-chained audit log',
              'Kill switch, pause hotkey, and call caps',
            ].map((item) => (
              <li key={item} className="flex items-start gap-2.5">
                <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--v2-accent)]" aria-hidden="true" />
                <span>{item}</span>
              </li>
            ))}
          </ul>

          <div className="mt-8 flex flex-wrap items-center gap-4">
            <PillButton href={GITHUB_URL} target="_blank" rel="noopener noreferrer">
              Get the source code
            </PillButton>
            <a
              href="./docs/"
              className="inline-flex min-h-11 items-center font-body text-sm text-[var(--v2-muted)] underline decoration-[var(--v2-line-strong)] underline-offset-4 hover:text-[var(--v2-headline)]"
            >
              Read setup docs
            </a>
          </div>
        </div>

        {/* Right column: Planned future tiers + early access form */}
        <div className="lg:col-span-5 flex flex-col gap-6">
          <div className="divide-y divide-[var(--v2-line)] border-y border-[var(--v2-line)]">
            <div className="py-5">
              <div className="flex items-baseline justify-between gap-3">
                <h3 className="font-display text-2xl font-normal text-[var(--v2-headline)]">Pro</h3>
                <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-[var(--v2-muted)]">
                  Planned · No price yet
                </span>
              </div>
              <p className="mt-1.5 font-body text-sm text-[var(--v2-muted)]">
                Synced run history, saved pipeline templates, priority fixes for site changes, and email support.
              </p>
            </div>

            <div className="py-5">
              <div className="flex items-baseline justify-between gap-3">
                <h3 className="font-display text-2xl font-normal text-[var(--v2-headline)]">Team</h3>
                <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-[var(--v2-muted)]">
                  Planned · No price yet
                </span>
              </div>
              <p className="mt-1.5 font-body text-sm text-[var(--v2-muted)]">
                Shared pipelines and approvals, exportable audit trails, per-person caps, and single sign-on.
              </p>
            </div>
          </div>

          <div className="rounded-[var(--v2-radius-card)] border border-[var(--v2-line)] bg-[var(--v2-card)] p-6">
            <h3 className="font-display text-2xl font-normal text-[var(--v2-headline)]">Ask for early access</h3>
            <p className="mt-1.5 font-body text-sm text-[var(--v2-muted)]">
              Not a checkout. Leave a note if you would use a hosted or team version later.
            </p>
            <WaitlistForm />
          </div>
        </div>
      </div>
    </Container>
  </div>
);
