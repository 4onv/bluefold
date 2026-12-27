# Changes

## 0.0.3

- **Connect a local agent.** On Home, choose [Connect an agent](docs/eval.md#connect-an-agent), select Codex or Claude Code, then choose Find sessions. Browse recent sessions by project without exporting a log.
- **Preview before importing.** Inspect recorded steps, tool outcomes and available token counts. Import up to 12 sessions from one project at a time. A completed session still needs a task label to score correctness.
- **Keep conversations private.** Bluefold reads session files locally on request. Raw chat, commands, tool names and file paths stay out of the saved trace. You can ask a separate assistant to review a summary after you approve it.

On 0.0.1 or 0.0.2, choose **Bluefold → Check for Updates… → Update**. From the previous 0.2.0–0.6.0 series, [install 0.0.3 manually once](docs/desktop.md#updating-bluefold).

## 0.0.2

- **Set a suite goal.** In a manual or agent-assisted plan, set a minimum pass rate or a required reduction in P95 duration, tokens per pass or cost per pass. A new failure prevents the suite from meeting its goal.
- **Review the evidence.** Verify shows the selected case beside the full comparison. Missing measurements and incomplete suites stay visible. Applying scoring rules preserves your draft reason and asks for fresh confirmation.
- **Return to a decision.** Repeat keeps the original scores, limits and goal result. Follow a regression into Diagnose to start the next experiment.
- **Check the running copy on Mac.** The full installer adds the application path to About Bluefold.

From 0.0.1, choose **Bluefold → Check for Updates… → Update**. This delivers the new evaluation features and keeps your existing native shell. From the previous 0.2.0–0.6.0 series, [install 0.0.2 manually once](docs/desktop.md#updating-bluefold).

## 0.0.1

Bluefold brings agent evaluation, research and model training into one desktop app for macOS, Windows and Linux.

- **Observe and evaluate.** Inspect traces, follow live logs and compare correctness, latency, token usage, cost and reliability.
- **Diagnose and improve.** Work manually or ask your own agent to [review up to 100 recent traces](docs/eval.md#ask-your-own-agent). Set a target, attach a saved paper and plan a change. Training is optional.
- **Verify and repeat.** [Test a prompt](docs/eval.md#test-a-prompt) on up to 12 approved inputs or import results from your own agent. Check for regressions and [record a decision](docs/eval.md#record-a-decision) to guide your next experiment.

**Moving from 0.2.0–0.6.0?** Version numbering has restarted. [Install 0.0.1 manually once](docs/desktop.md#updating-bluefold), then use **Check for Updates…** for future releases.
