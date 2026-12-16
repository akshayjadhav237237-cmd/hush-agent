# Demo script

**Written:** 2026-12-11. Three versions: a 90-second video, a 3-minute live demo and a longer walkthrough for people who ask "show me more". The words on screen match the real labels in the dashboard.

## Principles

1. **Say which mode you are in.** Demo mode is a simulated desktop. API only is a real build. Real mode drives real websites. Never let a viewer think one is another.
2. **Label anything sped up.** A small "sped up 8x" tag is enough.
3. **Show the quiet part.** The product is the *absence* of interruptions. Let the run go for a few seconds without touching anything, so the viewer feels it.
4. **Show one honest limit.** It builds trust faster than a perfect run.
5. **Never show a key, an email address, a signed-in account name or a private file.** Do not open the Credentials section of Settings on camera.

## Pre-flight (do this the day before, then again an hour before)

- [ ] A clean data folder (`HUSH_HOME`) so History is empty, or a prepared one with one finished run for the Insights and **Verify audit** shots.
- [ ] Gemini key saved in Settings. **Setup** shows a green pass on "Test the model".
- [ ] Browser at 125 to 150% zoom, dark theme, bookmarks bar hidden, notifications off, no other tabs.
- [ ] Screen at 1920 by 1080. Cursor highlighted. Do-not-disturb on.
- [ ] Run the exact idea you will use, once, and time it. Pick one that finishes in under three minutes in API only mode. If not, record it in full and speed it up.
- [ ] Have a **fallback tab** open: the dashboard in its simulated mode (`app.html?demo=1`, or the public site's panel). It needs no server and no key.
- [ ] Know the one question the run will ask, and your answer, so the pause looks natural. In Demo mode, set the **demo answer** in Settings so nothing blocks.

## Version 1: the 90-second video

Voice over a screen recording. No face needed. Subtitles on.

| Time | On screen | Voice over |
| ---- | --------- | ---------- |
| 0:00 to 0:08 | Two stacked lines of text: "Agents that ask permission every step." / "Agents that never ask." Both crossed out | "AI agents either interrupt you constantly, or run with nobody watching. Neither works." |
| 0:08 to 0:18 | The Run tab. Click a template card. The idea fills in. Press **Improve my idea**, then **Start run** | "Hush runs a software task from an idea and speaks only when a human decision is needed." |
| 0:18 to 0:38 | The Run tab during a run: **Status** moving through research, plan, build. **Activity** scrolling. **Live view** updating. No cursor movement | "You can leave. It researches, plans and builds, and shows you what it is doing in plain words." |
| 0:38 to 0:50 | The yellow **Hush needs you** card. Type a short answer. **Send** | "When it truly needs you, it asks one clear question." |
| 0:50 to 1:00 | Type "use a dark theme" in **Tell Hush something**. Press **Pause**, then **Resume** | "You can steer it, pause it or stop it at any time." |
| 1:00 to 1:12 | The run finishes. **Run report** card. **What it built**. **Open in browser**. The app appears | "When it is done you get a plain report and the project." |
| 1:12 to 1:24 | History tab. **Insights** strip. Click a run. Press **Verify audit**. A green result | "Every step is in a hash-chained log you can verify in one click." |
| 1:24 to 1:30 | End card: the asterisk mark, "Hush. Builds quietly. Speaks only when it must." and the repository address | "Hush. Open source. Early, and honest about it." |

**Do not add** music that drowns the voice, fake typing sounds, or any customer logo or quote.

## Version 2: the 3-minute live demo

For a mentor session, a judging panel or a meetup. Same story as the video, slower, with the safety and honesty parts added.

### Minute 0 to 0:30: the problem
Say it in your words, with one real example. Do not read from slides. Show the landing page for five seconds and move on.

### Minute 0:30 to 1:45: the run
1. Open the **Run** tab. Say: "I am in **Demo mode**: a simulated desktop, nothing real is opened." *(Or API only if you have prepared it. Say which.)*
2. Type or pick the idea. Press **Start run**.
3. While it works, **say nothing for five seconds.** Then: "That quiet is the point."
4. Point at **Status**, **Activity** and **Live view**.
5. When **Hush needs you** appears, read the question aloud and answer it.
6. **Pause**, leave a note, **Resume**.

### Minute 1:45 to 2:30: the proof
1. Open the finished **Run report**. Read one line of it.
2. Open **What it built**. Open it in the browser if it is real.
3. Go to **History**. Show **Insights**. Press **Verify audit**.
4. Say: "This is tamper-**evident**, not tamper-proof. Someone who can rewrite the whole file can forge it. That is in our threat model."

### Minute 2:30 to 3:00: honesty and the ask
- "The command allowlist is a guardrail, not a sandbox. There is a container option."
- "The desktop engine drives real websites. It is not verified end to end yet, and it may conflict with those sites' terms. The API engine is the one I would stand behind."
- The ask, from [PITCH_DECK.md](PITCH_DECK.md).

## Version 3: the longer walkthrough (about 8 minutes)

Add these, in this order, when someone asks to see more:

1. **Setup tab.** Show the readiness checks, a red one and its fix. Press **Test the model**.
2. **Pipeline tab.** Reorder a stage, switch one off, show the **preview**. Say that the safety rules at the end cannot be removed.
3. **Queue.** Add two ideas and let them run one after the other.
4. **Resume.** Stop a run and resume it from History.
5. **Docker.** Show `docker compose up` and the sign-in screen. Explain why the token is required off your own computer.
6. **Threat model.** Open [THREAT_MODEL.md](THREAT_MODEL.md) and read the "left over" column of one row.

## The desktop engine demo (only after it is verified)

Do **not** show this until it has had a full run on the live sites, watched by you, and the result is in [REAL_RUN.md](REAL_RUN.md).

- Start from a clean desktop with nothing private on screen. Use dedicated, throwaway accounts for Claude and Gemini.
- Choose **Real, visible**. Say: "Hands off the mouse and keyboard while it works."
- Show the safety nets **first**: press `Ctrl+Alt+K` and show the run stop with the exit message, then start again. Move the mouse to the top-left corner and show it abort.
- Never blur a mistake out. If it fails, say so and show the report. A failed run with a clear report is a good demonstration of the product.

## If something goes wrong

| What happens | Do this |
| ------------ | ------- |
| The model call fails or is slow | Say so. Switch to the prepared recording or the fallback tab. State that it is simulated |
| The run asks something unexpected | Answer it. That *is* the product |
| The network drops | Use the fallback tab and say it runs in the browser with no server |
| A key or private detail appears on screen | Stop sharing. Rotate the key after ([SECURITY.md](SECURITY.md) section 4) |
| Someone asks something you cannot answer | "I do not know yet. I will find out and tell you." Write it down |

## Recording tips

- Record at 1920 by 1080, 30 frames per second, with the system audio off. Record the voice over separately, in a quiet room.
- Zoom in on small text in editing, not by shrinking the window.
- Export a captioned version. Many people watch with the sound off.
- Keep the file under 50 MB for the repository. Host longer videos elsewhere.
- Put the video in `public/` and reference it in the landing page only after it is cut. Keep it from autoplaying with sound.
