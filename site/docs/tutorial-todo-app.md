---
title: "Tutorial: build a to-do app"
description: A start-to-finish walk through with API only mode. Write a good brief, run it, read the report, and make a second pass.
section: Tutorials
order: 1
---

You will build a small to-do app with Hush in about ten minutes, then improve it with a second run. You need the
[control panel running](/docs/getting-started/) and a Gemini API key saved.

## Step 1. Write a brief that works

Vague ideas get vague results. Compare:

| Weak | Better |
| ---- | ------ |
| "a todo app" | "A single-page to-do app. Add, complete and delete tasks. Show how many are left. Save tasks in the browser so they are still there after a reload. Clean, calm look with a dark theme. Works by opening index.html." |

A good brief says **what it does**, **what it stores and where**, **how it looks**, and **how it runs**. It does not ask for
accounts, payments or servers unless you really need them.

Paste the "better" version into the idea box, or type "a todo app" and press **Improve my idea** to see Hush do the rewriting.

## Step 2. Pick the mode

Choose **API only**. It needs nothing but your key.

## Step 3. Run it

Press **Start run**. Watch **Activity**. You will typically see:

1. `write_file PLAN.md`: the plan, features and file list.
2. A few `write_file` calls: `index.html`, `style.css`, `app.js`.
3. `read_file` and `list_files`: Hush checking its own work.
4. `write_file README.md`, then `finish` with a summary.

If Hush has a question, it appears in a yellow card. Answer it briefly.

## Step 4. Read the report and open the result

When the run ends, the **Run report** tells you the outcome and how far it got. In **What it built**, press **Open in browser**.
Try it: add a task, complete it, reload the page.

## Step 5. Make a second pass

Found something you would change? Each API run starts in a **fresh, empty project folder**, so a second run does not edit the first
one's files. Instead, write a fuller brief that includes the original and the changes, and run it again:

> A single-page to-do app. Add, complete and delete tasks. Show how many are left. Save tasks in the browser. Dark theme. Works by opening index.html. **Also add a filter for All, Active and Completed.**

While a run is going you can also steer it: press **Tell Hush something**, for example "use larger buttons on mobile", and Hush
reads it before its next step.

## Step 6. Keep what matters

- **Download .zip** from the project card.
- Save the brief as a template (**Save my idea as a template**) so you can reuse it.
- Look at **History → Insights** to see what the run cost in tokens.

## What to try next

- A harder idea, for example a small habit tracker with a weekly chart.
- Line up three ideas with the [run queue](/docs/queue-and-insights/) and come back later.
- [Edit the pipeline](/docs/templates-and-pipelines/) if you use the desktop engine.
