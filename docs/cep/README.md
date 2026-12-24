# Hush CEP Package

This folder holds the Community Engagement Project (CEP) deliverables for **Hush** (`0.9.0`, `agent/core/version.py`).

Hush is an open-source, Apache 2.0 agent that turns a plain project description into working software. It supports two execution modes: a Windows desktop engine that coordinates Claude, Gemini Deep Research, Antigravity, and Graphify, and an API engine that builds inside a confined folder using only the official model API.

Every file in this package separates verified facts from unverified claims. Where owner sign-off or personal details are required, placeholders are marked `[OWNER: ...]`.

## Contents

| File | Purpose | Audience |
| --- | --- | --- |
| [PRESENTATION_OUTLINE.md](PRESENTATION_OUTLINE.md) | 12-slide presentation outline with speaker notes, Q&A preparation, and a 12-minute time budget (plus a 3-minute cut). | Evaluators, judges, mentors |
| [ARCHITECTURE_DIAGRAM.md](ARCHITECTURE_DIAGRAM.md) | Mermaid `flowchart` and `sequenceDiagram` diagrams matching the actual modules, routes, and safety gates in this repository. | Engineers, technical reviewers |
| [DEMO_SCRIPT.md](DEMO_SCRIPT.md) | Timed, reproducible live demo script (5-minute primary flow, 3-minute compressed cut) with explicit fallback paths if network or UI stalls. | Presenter, backup operator |
| [COPYRIGHT_WRITEUP.md](COPYRIGHT_WRITEUP.md) | Draft copyright and intellectual property summary covering original code, third-party dependencies, media provenance, trademarks, and owner-review items. | Institutional reviewers, legal review |

## Grounding Facts (Version 0.9.0)

| Fact | Value | Source |
| --- | --- | --- |
| Agent version | `0.9.0` | `agent/core/version.py` |
| Web/dashboard package version | `0.1.0` (`private: true`) | `package.json` |
| License | Apache License 2.0 | `LICENSE` |
| Default model | `gemini-3.5-flash-lite` (`GEMMA_MODEL`) | `agent/core/constants.py` |
| Automatic fallback model | `gemma-4-26b-a4b-it` (`GEMMA_FALLBACK_MODEL`) | `agent/core/constants.py` |
| Optional secondary provider | `openai` (`gpt-4o`, `OPENAI_MODEL`) | `agent/core/constants.py` |
| Exit codes | `0` through `9` (`5` shared by model failure and human timeout) | `agent/core/constants.py` |
| Default step cap | `80` steps (`MAX_STEPS_DEFAULT`) | `agent/core/constants.py` |
| Unit test modules | `91` `test_*.py` files under `agent/tests/` | Repository tree |
| Physical human-verified desktop runs | `0 of 8` (`human_present: false` on all 8 recorded entries) | `verification/real_desktop_results.json` |

## Related Repository Documents

These CEP files do not replace the core repository documentation:

- [../../README.md](../../README.md) — project overview and quick start
- [../TECHNICAL_REFERENCE.md](../TECHNICAL_REFERENCE.md) — detailed module and boundary reference
- [../THREAT_MODEL.md](../THREAT_MODEL.md) — threat model and residual risks
- [../PITCH_DECK.md](../PITCH_DECK.md) — general pitch outline
- [../DEMO_SCRIPT.md](../DEMO_SCRIPT.md) — general video and live demo script
- [../MEDIA_CREDITS.md](../MEDIA_CREDITS.md) — hero and bento video provenance
- [../../verification/real_desktop_results.json](../../verification/real_desktop_results.json) — machine-readable desktop check log

## Status Before Submission

- [ ] `[OWNER: Review COPYRIGHT_WRITEUP.md placeholders and sign off on authorship/affiliation fields]`
- [ ] `[OWNER: Confirm presentation time slot and select either the 12-minute or 3-minute outline]`
- [ ] `[OWNER: Rehearse DEMO_SCRIPT.md once against a clean HUSH_HOME folder before presenting]`
- [ ] `[OWNER: Update verification counts if any of the 8 physical desktop runs are completed with a human present]`
