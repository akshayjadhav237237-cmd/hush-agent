---
title: Getting started
description: Install Hush on Windows, start the control panel and finish the Setup checks in about ten minutes.
section: Start here
order: 1
---

This page takes you from nothing to a working control panel. You do not need to use a terminal if you do not want to.

## What you need

| You want to... | You need |
| -------------- | -------- |
| Look around with a safe simulation (Demo mode) | Python 3.10 or newer, and a free Gemini API key |
| Build a project with just a key (API only mode) | The same: Python and a Gemini API key. Works on Windows, macOS and Linux |
| Drive Claude, Gemini and Antigravity on your desktop (Real modes) | Windows 10 or 11, Google Chrome, the Antigravity app, Graphify, and accounts you are allowed to automate |

If you only want to try Hush, start with **Demo** or **API only**. You can add the real desktop engine later.

## 1. Get a Gemini API key

Hush uses `gemini-3.5-flash-lite` by default, with `gemma-4-26b-a4b-it` as the automatic fallback, through the Gemini API. A free key is enough to start.

1. Open <https://aistudio.google.com/apikey> and create a key.
2. Keep the tab open. You will paste the key into Hush in a minute. **Do not paste it into a chat, an issue or a screenshot.**

Hush keeps your key in memory only. It is never written to disk. See [Privacy](/privacy/).

## 2. Install Hush

### Option A: the portable bundle (Windows)

1. Install [Python 3.10 or newer](https://www.python.org/downloads/). Tick **Add python.exe to PATH** in the installer.
2. Download the latest `hush-<version>-windows-portable.zip` from the [releases page](https://github.com/akshayjadhav237237-cmd/hush-agent/releases) and unpack it anywhere.
3. Double-click **Start-Hush.bat**. The first start installs Hush's Python packages, which takes a few minutes. Later starts take seconds.

Your browser opens the control panel by itself.

> [!NOTE]
> No release has been published yet while Hush is being prepared for launch. Until then use Option B. This note will be removed
> when the first release is out.

### Option B: from source

You need Python 3.10+ and Node.js 22.

```bash
git clone https://github.com/akshayjadhav237237-cmd/hush-agent.git
cd hush-agent
pip install -r agent/requirements.txt
npm ci
npm run build
cd agent
python -m server.app --open
```

On Windows you can instead double-click `Start-Hush.bat` in the project folder. It does the same steps for you.

### Option C: Docker (API only)

If you would rather run Hush on a server or a spare computer, see [Self-hosting](/docs/self-hosting/). The container runs the API
engine only.

## 3. Open the control panel

The control panel is a web page served from your own computer at <http://127.0.0.1:8765/>. Nothing is sent to anyone to show it.

If you open it for the first time, a short tour appears. You can skip it and open it again later from the **Help** tab.

## 4. Finish Setup

Open the **Setup** tab. Each line is a check with a status, and a plain explanation and a fix when something is missing.

1. **Gemini API key.** Go to **Settings**, paste your key under Credentials and press **Save settings**. Come back to Setup, press **Test the model** next to the API key line, and a pass means the key and the model work.
2. For the **API only** and **Demo** modes, that is all you need.
3. For the **Real** modes, the remaining checks cover Chrome, Playwright, signing in to Claude and Gemini, Antigravity and Graphify. Follow the fix text on each line. [The desktop engine guide](/docs/desktop-engine/) explains them in detail.

## 5. Try it

Go to the **Run** tab, choose **Demo**, leave the idea empty and press **Start run**. You will see Hush work through a simulated
desktop, stop to ask you a question, and finish with a report. Nothing real is opened or built.

When you are ready for something real, follow [Your first run](/docs/first-run/).

## If something goes wrong

- Press **Run doctor** in Settings, or open the [Troubleshooting guide](/docs/troubleshooting/).
- The footer of the control panel shows your version. Include it when you [ask for help](/support/).
