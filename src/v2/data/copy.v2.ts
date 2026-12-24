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
    { label: 'Status', href: '#status' },
    { label: 'FAQ', href: '#faq' },
    { label: 'Docs', href: './docs/' },
    { label: 'Control panel', href: './app.html' },
    { label: 'GitHub', href: GITHUB_URL, external: true },
  ] as NavItem[],
  hero: {
    eyebrow: 'Open source · Apache 2.0',
    wordmark: 'Hush',
    tagline: 'Builds quietly. Speaks only when it must.',
    paragraph:
      'Describe the project you want built. Hush runs through the Gemini API on any computer, or coordinates Claude, Gemini, and Antigravity on a Windows desktop. It stays silent until a sign-in, key, or decision needs you.',
    costNote: 'Software is free under Apache 2.0. You pay only your own model API usage.',
    ctaPill: 'See how it works',
    ctaPillHref: '#how',
    textLink: 'Read the source on GitHub',
    textLinkHref: GITHUB_URL,
    mediaCaption: 'Simulated desktop run loop. Video loads only when reduced motion is off.',
    cue: 'SCROLL',
  },
  manifesto: {
    eyebrow: 'Premise',
    aside: 'Quiet automation. Human in the loop only at the stop gates.',
    headline: {
      part1: 'Most coding tools wait for your next prompt. ',
      italic: 'Hush keeps moving until it cannot continue alone.',
      part2: ' It handles the hand-offs between tools and writes every action to an audit log.',
    },
    paragraph:
      'Claude plans. Gemini Deep Research reads the web. Antigravity writes code. Graphify maps the repository after each round so the next prompt starts from real files, not memory. Gemma 4 coordinates the loop.',
    lineA: 'No background chatter while a step is running.',
    lineB: 'One message when a gate trips.',
  },
  bento: {
    eyebrow: 'Architecture',
    title: {
      plain: 'Three moving parts. ',
      italic: 'One quiet loop.',
    },
    subtitle: 'Orchestrated by Gemma 4. Mapped by Graphify. Guarded by six stop gates.',
    tile1: {
      caption: 'Plan, research, build, map, repeat.',
    },
  },
  how: {
    eyebrow: 'How it works',
    title: {
      plain: 'From plain idea to ',
      italic: 'working rounds.',
    },
    paragraph: 'One rule governs the loop: keep going until a stop gate or step limit ends the run.',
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
          'Hush opens claude.ai in its own browser window, separate from your personal profile, pastes your idea, and waits for a research prompt.',
      },
      {
        tool: 'Gemini Deep Research',
        title: 'Research with Gemini',
        description:
          'That prompt goes to Gemini Deep Research. Reports can take 20 minutes or more, so Hush waits silently, reads the result, and hands it back to Claude to write build instructions.',
      },
      {
        tool: 'Antigravity + Graphify',
        title: 'Build, map, repeat',
        description:
          'Antigravity executes one build round. Graphify parses the produced code locally into a graph. Claude reads that map to draft the next prompt until the job finishes, hits your limit, or needs you.',
      },
    ],
  },
  watch: {
    eyebrow: 'While it works',
    title: { plain: 'Watch every move, ', italic: 'or walk away.' },
    paragraph:
      'On a desktop, Hush drives a real mouse and keyboard so nothing happens behind your back. A small pink cursor moves before every click, and a corner window reports the current step with Pause and Stop controls.',
    imageAlt:
      "Hush's pink cursor clicking and typing, with the frosted control window showing 'Clicking Send in Claude, step 12 of 80' and Pause and Stop buttons",
    caption:
      "Rendered by Hush's own drawing code (agent/core/overlay_*.py). On a real screen the window is roughly one-third this size and is excluded from model screenshots.",
    features: [
      {
        title: 'Pause and take over',
        text: 'Freezes before the next click or keystroke. Press again to resume; Hush re-reads the screen first.',
        code: 'Ctrl+Alt+P',
      },
      {
        title: 'Answer from your phone',
        text: 'Approval prompts arrive via ntfy with Yes and No buttons. Only a private topic shows buttons, and only exact yes or no replies count.',
        code: 'NTFY_TOPIC',
      },
      {
        title: 'Replay a run',
        text: 'Saves a time-lapse of captured frames with one plain caption per step in a single HTML file.',
        code: '--replay',
      },
      {
        title: 'Blur unrelated windows',
        text: 'Masks everything outside the active target window before screenshots leave your machine. Off by default.',
        code: '--privacy-shield',
      },
      {
        title: 'Cap calls and tokens',
        text: 'Tracks usage, warns at 80 percent of your budget, and exits cleanly at 100 percent with a checkpoint to resume.',
        code: '--max-calls 200',
      },
      {
        title: 'Kill switch',
        text: 'Ends the run immediately via hotkey or by pushing the mouse into the top-left corner. Active even while paused.',
        code: 'Ctrl+Alt+K',
      },
    ],
  },
  gates: {
    eyebrow: 'Attention gates',
    title: {
      plain: 'Silent until it ',
      italic: 'must',
      after: ' speak.',
    },
    paragraph:
      'Six policy gates decide when Hush stops. Code gates are hard stops enforced deterministically. Model gates rely on judgment and can miss edge cases. Each entry labels which is which.',
  },
  compare: {
    eyebrow: 'Before and after',
    title: {
      plain: 'What you stop ',
      italic: 'doing.',
    },
    paragraph: 'The same build cycle, run manually versus handed to Hush.',
    fileHeader: 'your-evening.diff',
    groups: [
      {
        label: '01 · Hand-offs',
        del: "Copy Claude's prompt into Gemini, wait, copy the report back, paste the build prompt into Antigravity. Repeat every round.",
        add: 'Hush transfers each output to the next window and checks the screen to confirm it landed.',
      },
      {
        label: '02 · Waiting',
        del: 'Keep a tab open and check back every few minutes to see if a long job finished or failed.',
        add: 'Stays quiet until it hits a login, key, or decision, then sends one prompt to the terminal, window, or phone.',
      },
      {
        label: '03 · Context',
        del: 'Write the next prompt from memory of what the codebase looked like earlier.',
        add: 'Graphify parses the code after each round so the next prompt starts from actual files and symbols.',
      },
      {
        label: '04 · Audit trail',
        del: 'Afterwards, there is no exact record of what was clicked, typed, or executed.',
        add: 'Every action enters a SHA-256 hash-chained log alongside a plain report and replay file.',
      },
    ],
  },
  status: {
    eyebrow: 'Verification status',
    title: { plain: 'Where Hush ', italic: 'stands today.' },
    paragraph:
      'Hush is early software. Automated tests run on every push, while real Windows hardware recordings are still pending. Read the split clearly before relying on it.',
    limitationsHref: './docs/limitations/',
  },
  faq: {
    eyebrow: 'FAQ',
    title: {
      plain: 'Straight ',
      italic: 'answers.',
    },
  },
  controlPanel: {
    eyebrow: 'Control panel',
    title: { plain: 'Try the ', italic: 'dashboard.' },
    paragraph:
      'Start runs, inspect pipeline order, answer gate prompts, and browse past runs. The hosted copy uses sample data only; nothing you click touches a real machine. Locally, run python -m server.app.',
    cta: 'Open demo dashboard',
    href: './app.html',
  },
  footer: {
    wordmark: 'Hush',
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
      { label: 'Gemma 4 docs', href: 'https://ai.google.dev', external: true },
    ],
    attribution:
      'Graphify is an independent open-source project by Graphify Labs (Apache 2.0). Claude, Gemini, and Antigravity belong to their owners; Hush is not affiliated with or endorsed by them.',
    license: 'Hush is licensed under Apache 2.0. Gemma 4 is released by Google under Apache 2.0.',
  },
} as const;
