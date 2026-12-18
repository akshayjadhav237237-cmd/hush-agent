import type { FaqItem } from "@/data/types";

// The questions shown on the landing page, in plain words. Answers must stay true: update them when the code changes.
export const EXTRA_FAQ_ITEMS: FaqItem[] = [
  {
    q: "Is Hush finished?",
    a: "No. It is early, pre-1.0 software. The safety rules, the control server and the dashboard have automated tests that run on every change. A complete build on Windows, driving the real Claude, Gemini and Antigravity from start to finish, has not been independently checked yet. The Known limitations page keeps this list current."
  },
  {
    q: "Do I need Windows?",
    a: "Only for the desktop engine, which drives Claude, Gemini and Antigravity on your screen. The API engine builds with the Gemini API alone, in its own folder, and runs anywhere Python 3.10 or newer runs, or in Docker. Either way you need a Gemini API key; a free one is enough to try it."
  },
  {
    q: "What does Hush cost?",
    a: "Nothing. Hush is open source under the Apache 2.0 licence. You pay your model provider for what you use, if anything: a free Gemini key covers small runs, and you can set a call or token limit so a run never goes past it. Paid Pro and Team plans are planned, not launched, and have no price yet."
  },
  {
    q: "Which model runs Hush, and why not just Claude?",
    a: "Claude and Gemini do the thinking you see on screen: Claude plans and writes build prompts, Gemini does the research. A separate, faster model does the clicking, reading and checking in between, through the Gemini API. By default that is gemini-3.5-flash-lite, because it answered reliably in testing while Gemma was often busy, with Gemma 4 as the automatic fallback. One setting makes Gemma 4 the main model."
  },
  {
    q: "Is it safe to let it use my mouse and keyboard?",
    a: "It is built to be stoppable at any moment: Ctrl+Alt+K or pushing the mouse into the top-left corner ends the run, and Ctrl+Alt+P pauses it so you can take over. Shell commands are limited to a short allowlist inside the project folder. It works in its own browser profile and never touches your personal browser windows. It is not a sandbox, though, so do not run it on a machine where a mistake would be costly."
  },
  {
    q: "What leaves my computer?",
    a: "Screenshots and short text go to the Gemini API so the model can see the screen; the privacy shield can blur everything except the window being worked in. Your prompts go to Claude and Gemini in a browser where you are signed in, just as if you typed them. If you set a ntfy topic, questions go to your phone. Hush itself sends nothing to us, and keeps its logs, reports and replays in its own folder."
  },
  {
    q: "How do I try it?",
    a: "Clone the repository, run pip install -r agent/requirements.txt, set GEMINI_API_KEY, then in the agent folder run python orchestrator.py --preflight to check your setup, and python orchestrator.py --engine api \"a to-do app\" for a first build that needs nothing but the key. The dashboard on this site is a demo with sample data; the Getting started guide covers the desktop engine."
  },
  {
    q: "What does not work well yet?",
    a: "Websites change, so a moved button can break a step until its selector is updated; Hush says which one and asks for help instead of guessing. Clicking from screenshots is less precise than clicking page elements. Gates that rely on the model noticing something, such as a captcha, can be missed. And the code it builds can be wrong: read and test it before you ship it."
  },
  {
    q: "Is automating Claude and Gemini allowed?",
    a: "That depends on each provider's terms, which can restrict automated use of their chat pages. The desktop engine uses your own signed-in accounts, one at a time, at a human pace. Read the terms of every service you connect, and consider a separate account for first runs. The API engine uses Google's documented API only. Switching between several accounts is off unless you turn it on."
  }
];
