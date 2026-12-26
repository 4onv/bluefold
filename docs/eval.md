# Agent Eval and Train

The desktop and browser windows share a local project. No GPU or agent account is required to read a trace, monitor a file, label an answer or compare results. Start at **Eval → Monitor**. The free-standing [collector](trace-watch.md) is optional.

## Try an investigation

Choose **Open sample project** in an empty monitor. This creates a separate project with 16 synthetic traces. Find RF-018 in version 1.7. The process completed, both refund lookups failed and the agent reported a settled payment. Compare this with RF-016, where the retry succeeded. Select a step to see its parent, duration and safe event fields. Replay only moves through recorded steps. It cannot perform a refund, send a message or execute a shell command.

![The RF-018 trace shows two tool failures, an OK runtime and a failed task](pictures/trace.png)

Open **Regression**. In the example, two fixes and one regression move the number of passes from 6/8 to 7/8. Open RF-012 on either side to inspect the evidence. Use the project menu to open a separate project for your own data.

![Paired scores show a regression alongside two fixes](pictures/regression.png)

## Bring a real trace

Choose **Import trace** and select a local UTF-8 file. Use **Live trace** to follow a path while the window is open. Either works before you create a project. Saving a first trace without a project creates one in the Bluefold folder in your home directory.

| Source | Input |
| --- | --- |
| [Codex](https://learn.chatgpt.com/docs/non-interactive-mode) | Standard output from `codex exec --json`, one session in JSON Lines |
| [Claude Code](https://code.claude.com/docs/en/headless) | Standard output from `claude -p --verbose --output-format stream-json` |
| [OpenTelemetry](https://opentelemetry.io/docs/specs/otlp/) | One JSON trace with resourceSpans, scopeSpans and spans. Use the hexadecimal OTLP trace and span IDs |

Each file can have at most 2 MiB and 5,000 JSONL lines or spans. Export one session or trace per file. Rotate long logs between runs. See the [Python API](api.md#agent-eval) for scripted imports. Third-party agents need to expose one of these formats. Signing into a review agent grants no access to the agents under test.

A trace has three different signals.

- Runtime status comes from the execution itself. Missing terminal events and unspecified OTLP status can leave it unknown.
- A failed tool call is a step to inspect. A later retry may have succeeded. Missing times produce an order view. Timed spans share a time axis so concurrent calls can overlap.
- Answer matching uses exact, case-sensitive equality after trimming outer whitespace. Missing text stays unverified. Supply comparable status labels if the original reply is free text. An imported external check can veto a match or mark it unverified. A failed answer or check always takes precedence.

Monitor shows the filtered records in this project, including failed or unscored tasks. P95 uses traces with known duration. Token totals use traces with both input and output counts. The date shown is when the record was saved. Metrics do not estimate costs or extrapolate to traffic you did not import.

## Ask your own agent

Local checks run without AI. Use the toolbar to choose a signed-in agent or a model server. That selection is shared with Train and Research. Switching agents affects future requests and leaves running jobs unchanged.

For a second opinion, open **Agent review**, inspect the proposed message and confirm the selected reviewer before choosing **Send for review**. Discovery can check program versions, sign-in status and configured model servers. The original log, case name, version and label text are excluded from the message. The adapter adds a review instruction and a response schema. A long trace contributes up to 128 steps with original numbering, prioritizing errors. Your account or provider may charge for the request.

The answer contains an observation, a hypothesis, a next check and step references. References must exist in the message. Check the explanation yourself. An answer cannot update labels or start a run. Editing labels clears the old review. A custom agent is a program you trust to run on your machine. Bluefold cannot control everything the program itself does. See [agent setup](../README.md#your-agent-your-own-sign-in).

## Keep a regression suite

Use **Label task** to supply an input, the expected answer and, when known, the actual answer. Select **Regression**. Give the same case the same name across versions. Each version has at most one regression record per case. The scorecard excludes changed inputs, changed targets and missing records from both columns. Unverified answers on matched cases stay in both denominators. A partial comparison describes only the matched cases. To represent a scheduled case that produced no answer, include a row with an empty response and any measured usage.

Choose **Score a new version**. Copy the JSONL inputs into your test environment, run the agent there and import its answers. Use one object per line.

```json
{"id":"RF-018","response":"unknown"}
```

Alternatively select **Local run** and choose a finished run, then its base or trained model. Each pass needs its own version name. This tests the model directly without the original orchestration or tools. An imported or locally generated answer has unknown runtime status. For an end-to-end check run the full agent in an isolated test environment and bring its fresh logs back.

## Evaluate an agent under limits

In **Regression**, enter a deadline in seconds or a cost cap in USD per request and choose **Apply**. A result must pass and meet every selected limit. A known overrun fails the limit check. Missing measurements leave it unresolved unless a failure is already known. These are retrospective checks. Enforcing a timeout during execution can produce different results.

Use a separate test to check a receipt, a hidden test suite or unauthorized changes. Include its result as `verdict` alongside the response. **Require external checks** treats a missing check as unverified even for a matching answer. This setting affects this comparison only. The monitor uses the recorded evidence. Agent review remains advisory. Check the source of each verdict yourself.

Store request totals including retries and failed work. Cost and tokens per pass divide the complete matched totals by passes, independent of limits. Missing telemetry stays unknown. Never assign a price of zero to an unpriced subscription. Editing an imported prompt or response clears its measurements. Changing the prompt, response or reference invalidates any external check.

Use **Check repeatability** with independent trials of one configuration against the selected baseline. Repeated responses are processed locally without creating traces. Include every trial, even if the response was empty. Run each case from a clean state, keep tools and permissions fixed, and check the exclusion counts before comparing rates. [Try the sample files](../examples/agent-eval/README.md).

## Send corrections to Train

1. Select **Training examples** in the label editor for a reviewed input and its corrected answer. Only enter material suitable for training. Raw log content is never turned into a training example automatically.
2. In **Train → Training examples**, choose SFT or DPO and select individual examples. DPO also needs an observed answer different from the preferred answer. Verify that preference yourself.
3. Choose **Continue to Train**. Bluefold writes a separate training file and fills in the method and file on the new run. Choose an independent practice file and, optionally, a reserved test file. Check the model, compute target and settings before starting.
4. After training, use **Open regression** to compare answers on the same labelled inputs.

The handoff checks overlapping case names and normalized inputs across active training and regression labels. A fingerprint of an exported training input keeps it out of subsequent regression sets in the same project, even if you delete its trace. Project test questions are excluded from export. These checks cannot recognize paraphrases, related events or a file you take outside the workflow. Keep separate task families for training, iteration and final acceptance.

## Storage and platforms

Structural records, user-entered labels and agent reviews live in `eval/traces.sqlite3` under the project. They are local and unencrypted. Source logs stay where you put them. Deleting a trace removes that record. Independent exports, trained runs and backups remain. Keep all of these files private.

Native Windows supports local trace import, monitoring, checks, labels, answer-file comparisons and training file preparation. Use [WSL 2](desktop.md#windows) for model execution, training and agent review. Open the same project folder through the appropriate path for each environment.
