---
title: Templates and pipelines
description: Start from a template, save your own ideas, improve a rough brief, and reorder or rewrite the stages Hush follows.
section: Guides
order: 4
---

## Templates

On the Run tab, **Start from a template** shows ready-made ideas: small, well-scoped projects that make good first runs. Click one
to fill the idea box, then edit it.

### Your own templates

Wrote an idea that worked well? Press **Save my idea as a template**, give it a name and it appears at the top of the gallery.
Templates are stored in your browser only. They are never uploaded. Clearing your browser data removes them.

## Improve my idea

Press **Improve my idea** to turn a rough sentence into a clear brief: who it is for, the four to six core features, and how it
should look. It makes one call to your model with your key, then shows the result. **Use this** puts it in the idea box, and you can
still edit it. If it is not better, press **Dismiss**.

A good brief:

- says what the app does and for whom,
- lists a small number of must-have features,
- says how it should work (for example "opens by double-clicking index.html" or "stores data in the browser"),
- leaves out wishes that need accounts, payments or other services.

## The pipeline

The **Pipeline** tab shows the stages Hush follows in the desktop engine:

1. **Research brief** (Claude writes a brief)
2. **Deep research** (Gemini investigates)
3. **Architecture and build prompt** (Claude plans the build)
4. **Build in Antigravity**
5. **Code graph review and next round** (Graphify, then Claude decides whether another round is needed)

You can:

- **Reorder** stages,
- **Switch off** a stage you do not need,
- **Rewrite** a stage's instructions,
- change the **maximum build rounds**.

A preview shows exactly what the orchestrator will be told.

> [!IMPORTANT]
> The safety and escalation rules are always added at the end, word for word, and cannot be removed or edited. Disabling a stage
> never disables a gate.

Your changes are saved in `agent/config/pipeline.json`, which is git-ignored. The shipped default lives in `pipeline.default.json`
and is never overwritten. Press **Reset to default** to return to it, then **Save**.

### Export and import

**Export** downloads your pipeline as a JSON file. **Import** loads one into the editor, checks it, and shows an error if it is not valid. Nothing changes until you press **Save**. Share
pipelines the way you would share a recipe: read what a pipeline says before you import it, because its instructions steer the agent.

The API engine does not use the pipeline. It has its own short, fixed instructions.
