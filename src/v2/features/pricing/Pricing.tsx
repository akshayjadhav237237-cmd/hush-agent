import React from 'react';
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
    points: ['API engine and desktop engine', 'Dashboard, live view, run reports', 'Audit log and kill switch', 'Apache 2.0 licence'],
  },
  {
    name: 'Pro',
    price: 'Planned',
    status: 'In design',
    blurb: 'For people who build with Hush every day.',
    points: ['Run history that follows you between machines', 'Saved templates and pipelines', 'Priority fixes for new site changes', 'Email support'],
  },
  {
    name: 'Team',
    price: 'Planned',
    status: 'In design',
    blurb: 'For teams that need control and a paper trail.',
    points: ['Shared pipelines and approvals', 'Exportable, tamper-evident audit trails', 'Usage limits per person', 'Single sign-on'],
  },
];

const EARLY_ACCESS = `${GITHUB_URL}/issues/new?title=${encodeURIComponent('Early access request')}&body=${encodeURIComponent(
  'What would you build with Hush, and would you use it on your own or with a team?',
)}`;

export const Pricing: React.FC = () => (
  <div className="w-full py-16 sm:py-24">
    <Container>
      <div className="mx-auto mb-12 max-w-2xl text-center">
        <div className="mb-4 flex justify-center">
          <Eyebrow label="[ PLANS ]" />
        </div>
        <h2 className="font-display text-3xl font-bold tracking-tight text-[var(--v2-headline)] sm:text-4xl md:text-5xl">
          Free today, <SerifItalic>built to grow.</SerifItalic>
        </h2>
        <p className="mt-4 text-sm leading-relaxed text-[var(--v2-muted)] sm:text-base">
          Hush is open source and free to run. The paid plans below are where we are heading, not products you can buy yet.
          Tell us what you would use them for.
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
      <div className="mt-10 flex justify-center">
        <PillButton href={EARLY_ACCESS} target="_blank" rel="noopener noreferrer">
          Ask for early access
        </PillButton>
      </div>
    </Container>
  </div>
);
