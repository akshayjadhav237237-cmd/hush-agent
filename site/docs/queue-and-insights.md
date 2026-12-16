---
title: Queue and insights
description: Line up several ideas to run one after another, and see how your runs are going: success rate, time, tokens and cost.
section: Guides
order: 6
---

## The run queue

Have more than one idea? Type the first, press **Add to queue**, type the next, and so on. Then press **Run queue**.

- Hush starts the first idea. When it **finishes well**, it starts the next.
- If a run ends any other way (stopped, killed, stuck, out of steps, an error), the queue **pauses** and tells you why, so you can
  read the report before spending more.
- You can add, remove or clear ideas at any time. **Pause queue** stops it from starting the next idea. It does not stop a run that is already going.
- While a run is going, **Run queue after this** lines the queue up to continue when it ends.

The queue is kept in your browser, so a reload does not lose it. It only advances while the control panel is open in a browser
tab, because the browser is what starts the next run. The server itself runs one run at a time.

## Insights

Open **History**. The **Insights** card at the top is computed from the run logs already on your computer. Nothing is sent
anywhere.

| Number | What it means |
| ------ | ------------- |
| Runs | How many runs are in the history, and how many were demos |
| Finished well | Of the **real** runs that ended, how many finished or produced a plan. Demo runs are left out so they cannot flatter the number |
| Time spent | Total run time, and the average for successful runs |
| Asked you | How many times Hush needed a person |
| Tokens used | Input and output tokens the model reported, summed across runs |

The small chart shows runs per day for the last 14 days.

### Estimating cost

Type your model's price per million input tokens and per million output tokens into the two boxes. Hush multiplies them by the
tokens used and shows an estimate. Hush ships **no built-in prices** because they change and a wrong number would look like a
fact. The numbers you type stay in your browser. It is an estimate, not a bill: your provider's invoice is the truth.

Runs from before token counts were recorded, or runs where the provider did not report tokens, show as zero tokens.
