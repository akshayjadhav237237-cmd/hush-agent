import React, { useState } from 'react';
import { Container } from '@/v2/ui/Container';
import { Eyebrow } from '@/v2/ui/Eyebrow';
import { SerifItalic } from '@/v2/ui/SerifItalic';
import { PillButton } from '@/v2/ui/PillButton';
import { GITHUB_URL } from '@/data/brand';

interface Plan {
  name: string;
  price: string;
  status: string;
  blurb: string;
  points: string[];
}

const PLANS: Plan[] = [
  {
    name: 'Open source',
    price: 'Free',
    status: 'Available now',
    blurb: 'Run Hush on your own computer with your own API key.',
    points: ['API engine and desktop engine', 'Dashboard, live view, reports and replays', 'Audit log, kill switch, usage limits', 'Apache 2.0 licence'],
  },
  {
    name: 'Pro',
    price: 'No price yet',
    status: 'Planned',
    blurb: 'For people who build with Hush every day.',
    points: ['Run history that follows you between machines', 'Saved templates and pipelines', 'Priority fixes for new site changes', 'Email support'],
  },
  {
    name: 'Team',
    price: 'No price yet',
    status: 'Planned',
    blurb: 'For teams that need control and a paper trail.',
    points: ['Shared pipelines and approvals', 'Exportable, tamper-evident audit trails', 'Usage limits per person', 'Single sign-on'],
  },
];

/** A public GitHub issue with the early-access form. Used when the site has no form service behind it. */
const EARLY_ACCESS = `${GITHUB_URL}/issues/new?template=early_access.yml`;

type SendState = 'idle' | 'sending' | 'done' | 'failed';

const inputClass =
  'w-full rounded-2xl border border-[var(--v2-line)] bg-black/40 px-4 py-3 text-sm text-[var(--v2-text)] placeholder:text-[var(--v2-muted)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--v2-accent)]';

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
      <p role="status" className="mt-6 rounded-2xl border border-[var(--v2-line)] px-4 py-4 text-sm text-[var(--v2-text)]">
        Thanks. You will hear from us only if early access opens, and about nothing else.
      </p>
    );
  }

  return (
    <form onSubmit={submit} className="mt-6 space-y-4">
      <div>
        <label htmlFor="waitlist-email" className="mb-2 block font-mono text-[10px] uppercase tracking-widest text-[var(--v2-muted)]">
          Email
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
        <label htmlFor="waitlist-use" className="mb-2 block font-mono text-[10px] uppercase tracking-widest text-[var(--v2-muted)]">
          What would you build? (optional)
        </label>
        <textarea
          id="waitlist-use"
          name="use"
          rows={3}
          maxLength={500}
          placeholder="A small tool for my team, a weekend project, client work..."
          value={use}
          onChange={(e) => setUse(e.target.value)}
          className={`${inputClass} resize-y`}
        />
      </div>
      {/* A hidden field that people never fill in. If it has a value, the sender was a bot. */}
      <div className="hidden" aria-hidden="true">
        <label>
          Leave this field empty
          <input type="text" name="website" tabIndex={-1} autoComplete="off" value={trap} onChange={(e) => setTrap(e.target.value)} />
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-4">
        <PillButton type="submit" disabled={state === 'sending'}>
          {state === 'sending' ? 'Sending...' : 'Ask for early access'}
        </PillButton>
        <a
          href={EARLY_ACCESS}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex min-h-11 items-center sm:min-h-0 text-sm text-[var(--v2-muted)] underline underline-offset-4 hover:text-[var(--v2-text)] focus-visible:outline-2 focus-visible:outline-[var(--v2-accent)]"
        >
          or open a public note on GitHub
        </a>
      </div>
      <p role="status" className="min-h-[1.25rem] text-sm text-[var(--v2-muted)]">
        {state === 'failed' ? (
          <>
            We could not save that from this page. Please{' '}
            <a
              href={EARLY_ACCESS}
              target="_blank"
              rel="noopener noreferrer"
              className="text-[var(--v2-text)] underline underline-offset-4"
            >
              open an early-access note on GitHub
            </a>{' '}
            instead. It is public, so leave out private details.
          </>
        ) : null}
      </p>
      <p className="text-xs leading-relaxed text-[var(--v2-muted)]">
        We use your address only to write to you about early access. See the{' '}
        <a href="./privacy/" className="underline underline-offset-4 hover:text-[var(--v2-text)]">
          privacy page
        </a>
        .
      </p>
    </form>
  );
};

export const Pricing: React.FC = () => (
  <div className="w-full py-16 sm:py-24">
    <Container>
      <div className="mx-auto mb-12 max-w-2xl text-center">
        <div className="mb-4 flex justify-center">
          <Eyebrow label="[ PLANS ]" />
        </div>
        <h2 className="font-display text-3xl font-bold tracking-tight text-[var(--v2-headline)] sm:text-4xl md:text-5xl">
          Free to run. <SerifItalic>Paid plans later.</SerifItalic>
        </h2>
        <p className="mt-4 text-sm leading-relaxed text-[var(--v2-muted)] sm:text-base">
          Hush is open source under Apache 2.0 and costs nothing beyond your own model use. Pro and Team are ideas, not
          products you can buy, and they have no price yet. If you would pay for one, tell us what it would need to do.{' '}
          <a href="./pricing/" className="underline underline-offset-4 hover:text-[var(--v2-text)]">
            Read the pricing page
          </a>
          .
        </p>
      </div>
      <div className="grid gap-5 md:grid-cols-3">
        {PLANS.map((p) => (
          <div key={p.name} className="flex flex-col rounded-[28px] border border-[var(--v2-line)] bg-[var(--v2-card)] p-6">
            <div className="flex items-center justify-between">
              <h3 className="font-display text-xl font-bold text-[var(--v2-headline)]">{p.name}</h3>
              <span className="font-mono text-[10px] uppercase tracking-widest text-[var(--v2-muted)]">{p.status}</span>
            </div>
            <p className="mt-2 text-2xl text-[var(--v2-text)]">{p.price}</p>
            <p className="mt-2 text-sm text-[var(--v2-muted)]">{p.blurb}</p>
            <ul className="mt-5 space-y-2 text-sm text-[var(--v2-text)]/85">
              {p.points.map((pt) => (
                <li key={pt} className="flex gap-2">
                  <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--v2-accent)]" aria-hidden="true" />
                  {pt}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      <div className="mx-auto mt-12 max-w-xl rounded-[28px] border border-[var(--v2-line)] bg-[var(--v2-card)] p-6 sm:p-8">
        <h3 className="font-display text-xl font-bold text-[var(--v2-headline)]">Ask for early access</h3>
        <p className="mt-2 text-sm text-[var(--v2-muted)]">
          Tell us what you would build, and whether you would use it alone or with a team.
        </p>
        <WaitlistForm />
      </div>
    </Container>
  </div>
);
