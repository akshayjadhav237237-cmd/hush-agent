import type { FaqItem } from "@/data/types";

export const EXTRA_FAQ_ITEMS: FaqItem[] = [
  {
    q: "Is Hush finished?",
    a: "No. It is early, pre-1.0 software. Its safety logic, control server and dashboard have automated tests. A complete real build with a live key, and a full run against the real Claude, Gemini and Antigravity on Windows, have not been independently verified yet. The Known limitations page keeps this list current."
  },
  {
    q: "Do I need Windows?",
    a: "Only for the desktop engine, which drives Claude, Gemini and Antigravity. API only mode builds with the Gemini API alone, in its own folder, and runs anywhere Python 3.10 or newer runs, or in Docker. You need a Gemini API key. A free one is enough to try it."
  },
  {
    q: "What does Hush cost?",
    a: "Hush is free and open source under the Apache License 2.0. You pay the model provider for what you use. Paid Pro and Team plans are planned, not launched, and have no price yet."
  },
  {
    q: "Terms and responsible use",
    a: "Scripting consumer chat interfaces and browser automation of third-party web services must comply with each respective provider's terms of service, which may restrict automated access. In Hush, multi-profile account switching (--account-switch) is strictly opt-in, disabled by default, and subject to rate cooldowns and session caps."
  }
];
