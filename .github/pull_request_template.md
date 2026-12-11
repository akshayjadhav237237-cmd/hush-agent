## What and why

<!-- One or two sentences. Say why the change is needed, not only what it does. -->

## How I checked it

<!-- Tick what you actually ran. Leave the rest unticked and say why. -->

- [ ] `ruff check .` and `ruff format --check .` (in `agent/`)
- [ ] `mypy .` (in `agent/`)
- [ ] `pytest` (in `agent/`)
- [ ] `npx tsc --noEmit` and `npm run build`
- [ ] Tried it by hand: <!-- what you clicked or ran -->

## Not tested

<!-- Anything you could not test (for example the desktop engine on Windows). Be honest. -->

## Checklist

- [ ] No secrets, tokens or personal data in the diff, tests or screenshots
- [ ] No shell strings and no disabled TLS verification
- [ ] Docs and `CHANGELOG.md` updated if users would notice the change
- [ ] Tests added or updated for behaviour changes
