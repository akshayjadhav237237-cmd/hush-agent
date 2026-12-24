---
title: "Tutorial: run replay"
description: Record a local time-lapse of what Hush saw and did, scrub it in replay.html, rebuild it with --replay, or export redacted JSON.
section: Tutorials
order: 4
---

Every screenshot Hush saves for the live view is also saved as a small JPEG inside the run folder. When the run ends, Hush packs those frames into one standalone file: `replay.html`.

## Privacy and storage limits

- **Local only:** Frames and `replay.html` stay inside `runs/<run-id>/` on your computer. Nothing is uploaded.
- **No typed text or prompts:** Captions come from `audit.jsonl` action labels (for example, "Clicking a button" or "Waiting for you"). Typed text and prompts are never included.
- **Size caps:**
  - Width resized to **720 px**, JPEG quality **55**.
  - Minimum **1 second** between saved frames.
  - Duplicate frames are skipped.
  - At most **150 frames** and **24 MB** per run. When a cap is hit, Hush drops every second older frame and keeps the first and newest.

## 1. Open a replay

When a run finishes, open:

```text
runs/<run-id>/replay.html
```

It works offline in any browser with no server needed.

## 2. Control playback

| Control | Action |
| ------- | ------ |
| **Play / Pause** button or <kbd>Space</kbd> | Start or stop playback |
| **Seek slider** | Jump to any frame |
| <kbd>Left</kbd> / <kbd>Right</kbd> arrow | Step one frame back or forward |
| **Speed menu** | Switch between `0.5x`, `1x`, `2x`, and `4x` |

Each caption shows the timestamp offset from the first frame and marks browser captures with `(browser)`.

## 3. Rebuild a replay from the command line

To regenerate `replay.html` for the latest run:

```bash
python orchestrator.py --replay
```

To target a specific run folder:

```bash
python orchestrator.py --replay <RUN_ID>
```

Hush prints the path to the generated `replay.html`. If the run has no saved frames (for example, an API-only run without screenshots or a run with recording disabled), it reports that there is nothing to show.

## 4. Export a redacted JSON timeline

If you need a text timeline instead of screenshots, export `audit.jsonl` with `export_replay.py`:

```bash
python export_replay.py runs/<run-id>/audit.jsonl
```

The JSON summary includes event types, tool names, character counts, and hashes—never raw clipboard text or secrets.

## 5. Turn recording off

To disable replay frame recording before starting a run:

```bash
export HUSH_REPLAY=0
```

In Windows PowerShell:

```powershell
$env:HUSH_REPLAY = "0"
```

## Related pages

- [The audit log](/docs/audit-log/) — how `audit.jsonl` is hash-chained and verified.
- [Command-line reference](/docs/cli/) — `--replay` and `--privacy-shield` flags.
- [Configuration reference](/docs/configuration/) — `HUSH_REPLAY` and `HUSH_PRIVACY_SHIELD`.
