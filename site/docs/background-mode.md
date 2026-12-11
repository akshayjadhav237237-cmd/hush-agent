---
title: Background mode
description: Let Hush work in a hidden browser while you keep using your computer.
section: Guides
order: 3
---

In **Real, background** mode, Claude and Gemini work in a hidden (headless) browser and Antigravity is minimized, so you can keep
working in other windows.

## Before you use it

- Sign in once with **Open sign-in window** on the Setup tab. Background mode reuses that login, so it needs to exist first.
- Run at least one supervised [desktop run](/docs/desktop-engine/) so you know the workflow works on your machine.

## What changes

| | Visible | Background |
| - | ------- | ---------- |
| Browser | A Chrome window you can watch | Hidden |
| Antigravity | In front | Minimized |
| Mouse and keyboard | Hands off | Free to use, mostly |
| Live view | Screenshot of the desktop or page | Screenshot of the hidden page |

Because the browser is hidden, a login or CAPTCHA cannot be shown to you. Hush asks you in the control panel, and you may need to
switch back to **Real, visible** to complete it.

## Honest caveats

- Antigravity is a desktop app and cannot be fully hidden. Hush minimizes it. Some actions need it on top briefly, so you may see it flash.
- A long run holds a hidden browser open. Close other heavy programs if your computer slows down.
- Keep your hands off Antigravity's window while Hush is using it.

## Turn it on

On the Run tab, choose **Real, background**. Or in Settings, switch on **Background mode**. On the command line: `--background`.
