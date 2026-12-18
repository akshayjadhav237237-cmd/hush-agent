import type { Gate } from "@/data/types";

// The six reasons Hush stops and asks you. "code" gates are enforced by the program itself; "model" gates rely on
// the model noticing the situation on screen, so they can be missed.
export const ATTENTION_GATES: Gate[] = [
  {
    id: "gate-auth-captcha",
    title: "Sign-ins and captchas",
    detects: "A login page, a captcha, or a two-factor code that only you can deal with.",
    action: "Stops and asks you to sign in yourself. It is told never to guess passwords or solve captchas.",
    icon: "ShieldAlert",
    enforcement: "model"
  },
  {
    id: "gate-missing-credentials",
    title: "Missing keys or a paywall",
    detects: "An API key that is missing or expired, or a service asking for payment or a plan upgrade.",
    action: "Stops and tells you what is missing. Paying or upgrading is always left to you.",
    icon: "KeyRound",
    enforcement: "model"
  },
  {
    id: "gate-ambiguous-requirement",
    title: "A decision only you can make",
    detects: "Your idea can be read two ways, or a choice comes up that you should make, such as a database or a sign-in method.",
    action: "Asks one question in the terminal, the control window or on your phone, and waits.",
    icon: "HelpCircle",
    enforcement: "model"
  },
  {
    id: "gate-destructive-command",
    title: "Risky commands",
    detects: "A shell command outside a short allowlist (git, npm, node, python, pip and a few file commands), or a path outside the project folder.",
    action: "Blocked before it runs and written to the audit log.",
    icon: "Terminal",
    enforcement: "code"
  },
  {
    id: "gate-repeated-failure",
    title: "Going in circles",
    detects: "The same screen or action again and again, a code graph that has not changed for two rounds, or the step limit (80 by default). It cannot tell whether the code compiles.",
    action: "Asks you what to do, and stops with a plain report if it is still stuck. You can resume the run later.",
    icon: "RefreshCw",
    enforcement: "code"
  },
  {
    id: "gate-scope-drift",
    title: "Wandering off the brief",
    detects: "Work you did not ask for: rewrites, extra features, or dependencies nobody mentioned.",
    action: "Asks you before going further.",
    icon: "Compass",
    enforcement: "model"
  }
];
