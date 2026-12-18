import { GITHUB_URL } from '@/data/brand';

export interface NavItem {
  label: string;
  href: string;
  external?: boolean;
}

export const COPY_V2 = {
  nav: [
    { label: 'How it works', href: '#how' },
    { label: 'Gates', href: '#gates' },
    { label: 'FAQ', href: '#faq' },
    { label: 'Docs', href: './docs/' },
    { label: 'Control panel', href: './app.html' },
    { label: 'GitHub', href: GITHUB_URL, external: true },
  ] as NavItem[],
  hero: {
    wordmark: 'HUSH',
    tagline: 'Builds quietly. Speaks only when it must.',
    paragraph:
      'Describe what you want made. Hush builds it with the Gemini API on any computer, or hands the work between Claude, Gemini and Antigravity on your Windows desktop. It speaks up only when it needs you.',
    ctaPill: 'See how it works',
    ctaPillHref: '#how',
    textLink: 'View on GitHub',
    textLinkHref: GITHUB_URL,
    cue: 'SCROLL',
  },
  manifesto: {
    eyebrow: '[ HUSH ]',
    headline: {
      part1: 'We are builders of quiet automation, ',
      italic: 'working while you are away.',
      part2:
        ' We hand the copy-paste between AI tools to Gemma 4, so you only step in when it truly matters.',
    },
    paragraph:
      'Over a build, Hush plans with Claude, researches with Gemini Deep Research, builds in Antigravity and maps the result with Graphify, so every round starts from the real code. Each step is written to an audit log you can verify.',
    lineA: 'Desktop automation with a human in the loop only when needed.',
    lineB: 'Built with Gemma 4.',
  },
  bento: {
    title: {
      plain: 'Quiet automation for busy builders.',
    },
    subtitle: 'Orchestrated by Gemma 4. Remembered by Graphify.',
    tile1: {
      caption: 'Plan. Build. Verify.',
    },
  },
  how: {
    eyebrow: '[ HOW IT WORKS ]',
    title: {
      plain: 'From idea to ',
      italic: 'first build.',
    },
    paragraph: 'One rule drives the loop: keep going until it cannot continue without you.',
    nodes: [
      { id: 'plan', label: 'step/plan' },
      { id: 'research', label: 'step/research' },
      { id: 'build', label: 'step/build' },
    ],
    phases: [
      {
        tool: 'Claude',
        title: 'Plan with Claude',
        description:
          'Hush opens claude.ai in its own browser window, never your personal one, pastes your idea and waits for Claude to write a research prompt.',
      },
      {
        tool: 'Gemini Deep Research',
        title: 'Research with Gemini',
        description:
          'The prompt goes to Gemini Deep Research. A report can take 20 minutes or more, so Hush waits, reads it when it is done and hands it back to Claude, which turns it into build prompts.',
      },
      {
        tool: 'Antigravity + Graphify',
        title: 'Build, map, repeat',
        description:
          'Antigravity builds one round. Graphify maps the code it produced and Claude writes the next prompt from that map. The loop ends when the work is done, the step limit is hit, or Hush needs you.',
      },
    ],
  },
  watch: {
    eyebrow: '[ WHILE IT WORKS ]',
    title: { plain: 'Watch every move, ', italic: 'or walk away.' },
    paragraph:
      'Hush drives a real mouse and keyboard, so it shows you what it is doing. A small pink cursor glides to each button before it clicks, and a frosted window in the corner says what is happening and lets you pause, stop or answer.',
    imageAlt:
      "Hush's pink cursor clicking and typing, with the frosted control window showing 'Clicking Send in Claude, step 12 of 80' and Pause and Stop buttons",
    caption: "Drawn by Hush's own code. On a real screen the window is about a third of this size, and it is hidden from the screenshots the model sees.",
    features: [
      {
        title: 'Take over any time',
        text: 'Press the keys and the agent freezes before its next click or keystroke. Press them again to hand back; Hush looks at the screen again before it continues.',
        code: 'Ctrl+Alt+P',
      },
      {
        title: 'Answer from your phone',
        text: 'Approval questions arrive as a notification with Yes and No buttons. Only a private topic gets buttons, and only an exact yes or no counts.',
        code: 'NTFY_TOPIC',
      },
      {
        title: 'Replay a run',
        text: 'Each run leaves a time-lapse of what Hush saw, with one plain caption per step, in a single HTML file you can scrub through.',
        code: '--replay',
      },
      {
        title: 'Keep the rest private',
        text: 'Blurs everything outside the window Hush is working in before a screenshot leaves your computer. Off by default.',
        code: '--privacy-shield',
      },
      {
        title: 'Set a budget',
        text: 'Counts model calls and tokens, warns at 80 percent of the limit you set and stops cleanly at 100, ready to resume later.',
        code: '--max-calls 200',
      },
      {
        title: 'Stop everything',
        text: 'A hotkey, or pushing the mouse into the top-left corner, ends the run straight away. Both work while Hush is paused, too.',
        code: 'Ctrl+Alt+K',
      },
    ],
  },
  gates: {
    eyebrow: '[ ATTENTION GATES ]',
    title: {
      plain: 'Silent until it ',
      italic: 'must',
      after: ' speak.',
    },
    paragraph:
      'Six policy gates decide when Hush stops. Some are enforced in code, others are judged by the model, and each card says which.',
  },
  compare: {
    eyebrow: '[ BEFORE AND AFTER ]',
    title: {
      plain: 'What you stop ',
      italic: 'doing.',
    },
    paragraph: 'The same build, done by hand and with Hush.',
    fileHeader: 'your-evening.diff',
    groups: [
      {
        label: '01 // HAND-OFFS',
        del: "Copy Claude's prompt into Gemini, wait, copy the report back, paste the build prompt into Antigravity. Again every round.",
        add: 'Hush moves each output to the next tool and checks the screen to confirm it landed.',
      },
      {
        label: '02 // WAITING',
        del: 'Keep a tab open and check back every few minutes in case something finished or broke.',
        add: 'It stays quiet until it needs a sign-in, a key or a decision, then asks once: in the terminal, the control window or on your phone.',
      },
      {
        label: '03 // CONTEXT',
        del: 'Write each new prompt from memory of what the code looked like last time.',
        add: 'Graphify maps the code after every round, so the next prompt starts from the code as it really is.',
      },
      {
        label: '04 // RECORD',
        del: 'Afterwards, nobody can say exactly what was clicked, typed or run.',
        add: 'Every action goes into a hash-chained audit log, and each run leaves a plain report and a replay.',
      },
    ],
  },
  status: {
    eyebrow: '[ STATUS ]',
    title: { plain: 'Where Hush ', italic: 'stands today.' },
    paragraph:
      'Hush is early software. Here is what is tested, what has been checked on real hardware, and what has not, so you can decide for yourself.',
    limitationsHref: './docs/limitations/',
  },
  faq: {
    eyebrow: '[ FAQ ]',
    title: {
      plain: 'Straight ',
      italic: 'answers.',
    },
  },
  controlPanel: {
    eyebrow: '[ CONTROL PANEL ]',
    title: { plain: 'Click around ', italic: 'the dashboard.' },
    paragraph:
      'Start runs, reorder the pipeline, answer questions and look back at past runs. The copy on this site runs on sample data, so nothing you click does anything real. On your own computer, python -m server.app connects it to real runs.',
    cta: 'Open the demo dashboard',
    href: './app.html',
  },
  footer: {
    wordmark: 'HUSH',
    tagline: 'Builds quietly. Speaks only when it must.',
    madeBy: 'Built by Akshay Jadhav.',
    madeByHref: 'https://github.com/akshayjadhav237237-cmd',
    quickLinks: [
      { label: 'How it works', href: '#how' },
      { label: 'While it works', href: '#watch' },
      { label: 'Gates', href: '#gates' },
      { label: 'Status', href: '#status' },
      { label: 'FAQ', href: '#faq' },
      { label: 'Control panel', href: './app.html' },
    ],
    resourceLinks: [
      { label: 'Documentation', href: './docs/' },
      { label: 'About', href: './about/' },
      { label: 'Pricing', href: './pricing/' },
      { label: 'Security', href: './security/' },
      { label: 'Privacy', href: './privacy/' },
      { label: 'Terms', href: './terms/' },
      { label: 'Changelog', href: './changelog/' },
      { label: 'Roadmap', href: './roadmap/' },
      { label: 'Support', href: './support/' },
    ],
    projectLinks: [
      { label: 'GitHub repository', href: GITHUB_URL, external: true },
      { label: 'Graphify', href: 'https://graphify.com', external: true },
      { label: 'Gemma 4 documentation', href: 'https://ai.google.dev', external: true },
    ],
    attribution:
      'Graphify is a separate open-source project by Graphify Labs, used under its Apache 2.0 license. Claude, Gemini, Antigravity and other names belong to their owners; Hush is not affiliated with or endorsed by them.',
    license: 'Hush is Apache 2.0 licensed. Gemma 4 is released by Google under the Apache 2.0 license.',
  },
} as const;
