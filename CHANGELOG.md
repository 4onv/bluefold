# Changes

## Next version

- **Personalize Bluefold.** Open [Settings](docs/desktop.md#settings) with the toolbar gear, **⌘,** or **Ctrl+,**. Pick fonts, text size and appearance, choose an agent, configure workflow defaults and control recent activity. The desktop installer also adds update controls to Settings.

## 0.1.1

- **Choose a model for each agent.** The agent menu lists the models your agent offers and how much effort each one can spend. Search the list or type an ID. Bluefold remembers the last choice for each agent. The CLI has `bluefold agents models` and `--effort`.
- **See your plan’s usage before you start.** The toolbar, the agent menu and **Agents** show how much of your Claude Code or Codex plan is used and when each limit resets. The numbers come from the agent’s own program. Bluefold never reads your sign-in, and no request goes to a model. Cursor’s CLI does not report usage, so Bluefold links to your account page. In the CLI, use `bluefold agents usage`. [What each agent reports](https://github.com/bluefold-ai/bluefold/blob/v0.1.1/README.md#choose-a-model-and-check-your-usage)
- **Count Bluefold’s own requests.** **Agents** lists requests and tokens for each agent, model and purpose. An improvement shows its tokens for each round, including proposals that were refused. Earlier versions left those out.
- A message about a reached limit says when the limit resets.
- Fixed: a model you typed for Cursor also became the default in Cursor’s CLI. If you did this in an earlier version, check which model the CLI uses.
- Fixed: an agent such as Claude Code showed as unavailable when its model was saved through the Python API.

On 0.0.1 or later, choose **Bluefold → Check for Updates… → Update**. From the previous 0.2.0–0.6.0 series, [install 0.1.1 manually once](docs/desktop.md#updating-bluefold).

## 0.1.0

- **Try the whole loop offline.** Choose **Open sample project → Try a fix**. Choose a refund policy, inspect three rounds of simulated results and export a [change review](docs/eval.md#share-a-change-review). No account or GPU is required.
- **Review the evidence.** Open an aggregate change report from Regression. Check failures, missing measurements and limits, then copy or save a Markdown summary without case text or identifiers.
- **Check stability.** Repeat a workflow up to five times on the same tasks. Inspect inconsistent answers first and see which cases pass every time.
- **Run a workflow.** Test a planned change with a trusted local program. Review the inputs first, then compare actual answers, elapsed time and any reported usage with the recorded version.
- **Compare two prompts.** Open [Improve → Prompt experiment](docs/eval.md#compare-two-prompts) on a regression case. Write a new instruction or ask your agent for a draft based on a local finding. Review both requests before running the experiment.
- **Inspect the differences.** Bluefold tests the current and proposed instructions on the same inputs, scores the answers locally and shows fixes and regressions. Reopen saved results from **Improve**. These trials test text responses without replaying tools.
- **Connect a local agent.** Choose [Home → Connect an agent](docs/eval.md#connect-an-agent), select Codex or Claude Code, then choose **Find sessions**. Preview the recorded steps and import up to 12 sessions from one project at a time.
- **Understand your traces.** [Monitor](docs/eval.md#understand-your-traces) checks the latest 100 matching records for tool errors, missing task evidence and unusually high duration or token use. Find tasks that failed despite a successful runtime, then open a trace to see the evidence and what to check next.
- **Measure efficiency.** See tokens and reported cost per passed task when measurements are complete. Label the task to establish correctness, even when the process finished successfully.
- **Keep conversations private.** Local session imports exclude raw chat, commands, tool names and paths. Monitor works offline. You can preview a summary and approve it for an optional agent review.

On 0.0.1 or 0.0.2, choose **Bluefold → Check for Updates… → Update**. From the previous 0.2.0–0.6.0 series, [install 0.1.0 manually once](docs/desktop.md#updating-bluefold).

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
