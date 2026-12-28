# Bluefold

**Build better agents and models. Run them more efficiently.**

Bluefold is an open-source AI agent for AI researchers, engineers, and infrastructure teams. Debug agents, fine-tune models, and optimize inference in one workspace.

**[Explore experiments in Bluefold Labs](https://bluefold-ai.github.io/bluefold/labs/)** · [Download Bluefold](https://bluefold-ai.github.io/bluefold/#download) · [Website](https://bluefold-ai.github.io/bluefold/) · [Python API](docs/api.md) · [Community](#community)

Try these experiments in your browser. No account, installation, or GPU needed.

| Experiment | What to try | Run locally |
| --- | --- | --- |
| [**Inference optimization**](https://bluefold-ai.github.io/bluefold/paper/?k=3&q=Q08#order) | In one Qwen2.5 1.5B recording, three samples used **40% fewer tokens** than five. Both settings solved the same **8 of 16** problems. See which answers change when you reverse the order. | [Replay the votes](examples/paper-to-experiment/) |
| [**Model post-training**](https://bluefold-ai.github.io/bluefold/labs/template-overlap/) | In a synthetic support dataset, **0 of 40** test prompts appeared verbatim in training. Hide the product names and **all 40** match a training template. | [Audit your data](examples/template-overlap/#audit-your-own-data) |
| [**Agent evaluation**](https://bluefold-ai.github.io/bluefold/#example) | Would you ship a simulated refund agent that improved from **6/8 to 7/8**? Inspect the case it used to get right, then set a **2 s** deadline. | [Trace the failure](#turn-failures-into-tests) |

[Benchmark inference](#optimize-inference) · [Try fine-tuning](#try-fine-tuning) · [Test your own agent](#test-your-own-agent) · [Turn a paper into an experiment](#from-paper-to-experiment)

The desktop app runs on macOS, Windows, and Linux. Work manually or connect [Codex, Claude Code, or a local model](#your-agent-your-own-sign-in). You review what goes to your assistant and decide which changes to keep.

## Turn failures into tests

A [refund agent](https://bluefold-ai.github.io/bluefold/ai-agent-evaluation/) says `settled`. Both lookups failed. The runtime finished normally, but the agent gave the wrong answer. **How do you fix that without breaking refunds that have a receipt?**

[![Bluefold shows RF-018 with a failed task, an OK runtime and two HTTP 503 errors in the execution trace](site/assets/eval.png)](https://bluefold-ai.github.io/bluefold/#desktop)

On a fresh [**Home** screen](site/assets/home.png), choose **Open sample project**. Bluefold opens RF-018 in a separate project. You can investigate all eight simulated refunds offline without a model, GPU or account.

| Step | What to try |
| --- | --- |
| [**Evaluate**](site/assets/score.png) | Open **Evaluate** in the sidebar. Version 1.7 passed 6/8 cases. With RF-018 selected, choose **Diagnose selected case**. |
| [**Diagnose**](site/assets/diagnose.png) | Compare RF-018 with RF-011. The agent answered `settled` in both cases, but only RF-011 had a receipt. Choose **Plan a targeted change**. |
| [**Improve**](site/assets/improve.png) | Select **Prompt** and enter “Return unknown when both refund lookups fail.” Choose **Set a suite goal**, enter **85** for **Minimum pass rate (%)** and choose **Save change**. |
| [**Verify**](site/assets/verify.png) | Choose **Verify change**. Version 1.8 passed 7/8 cases (87.5%), yet **Suite goal missed** appears because a previously passing case failed. Select **Investigate RF-012** to see why Bluefold blocked the change. |

**The sample compares two recorded versions.** It shows how a higher score can hide a regression. Your proposed prompt still needs a [fresh experiment](docs/eval.md#compare-two-prompts). You can also [compare the eight cases in your browser](https://bluefold-ai.github.io/bluefold/#example).

## Download Bluefold 0.2.0

**On 0.0.1–0.1.6?** This release updates the desktop runtime. Stop local training first. Choose **Bluefold → Check for Updates…** and follow the prompts to install the full package, or download it below.

**On a legacy 0.2.0–0.6.0 build?** We reset the version number. [Install 0.2.0 manually once](docs/desktop.md#updating-bluefold) to resume in-app updates.

| Platform | Installer |
| --- | --- |
| macOS | [Apple silicon](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.0/Bluefold-0.2.0-mac-arm64.dmg) · [Intel](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.0/Bluefold-0.2.0-mac-x64.dmg) |
| Windows x64 | [Installer](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.0/Bluefold-0.2.0-win-x64.exe) |
| Linux x64 | [AppImage](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.0/Bluefold-0.2.0-linux-x64.AppImage) · [Debian / Ubuntu](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.0/Bluefold-0.2.0-linux-x64.deb) |

[Desktop setup](docs/desktop.md) · [In-app updates](docs/desktop.md#updating-bluefold) · [Python wheel](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.0/bluefold-0.2.0-py3-none-any.whl) · [SHA256SUMS](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.0/SHA256SUMS) · [Release notes](https://github.com/bluefold-ai/bluefold/releases/tag/v0.2.0)

Each installer includes Python and uv. Download training tools and model weights when you need them. The Mac app is ad hoc signed without Apple notarization. The Windows installer is unsigned. If your system blocks installation, keep its protections in place and use the [command line](#command-line) where permitted.

Windows supports local evaluation in native mode. For agent calls and training on Windows, use [WSL 2](docs/desktop.md#train-with-wsl-2). Local training on macOS requires Apple silicon. See [tested configurations and limitations](#tested-and-not-tested).

## Start

### Test your own agent

On **Home**, use **Manual** mode to work locally. Native Windows opens in this mode. If you already have a project open, choose **New project** from the project menu to keep your evaluation separate.

| What you have | Choose on Home | Next step |
| --- | --- | --- |
| Expected answers and responses | [Import agent results](docs/eval.md#start-with-your-own-results) | Choose a JSONL file, enter a baseline version and select **Evaluate baseline**. [Try three example tasks](examples/agent-eval/baseline.jsonl). |
| [A Python agent](site/assets/connect.png) | [Connect an agent → My app](docs/connect.md#run-your-own-script) | Choose **Detect** to inspect the project locally. Check the script, interpreter and tracing adapter before **Run and capture**. Only run code you trust. |
| An app that exports OpenTelemetry traces | [Connect an agent → Receive traces](docs/connect.md#receive-traces) | Choose **Start receiver**. Point your OTLP/HTTP exporter at the local endpoint, run a task and choose **Finish and save**. |
| Local Codex or Claude Code sessions | [Connect an agent](docs/eval.md#connect-an-agent) | Choose **Find sessions**, select a project and preview the steps before importing. |
| A runtime log | [Import a trace](docs/eval.md#bring-a-real-trace) | Open **Monitor** to inspect tool calls and timing. For an unverified task, choose **Label task** to record expected and observed answers. |

**Trace a failure.** [Try a LangGraph refund lookup](docs/connect.md#try-a-refund-lookup) with a simulated model. Watch a tool fail and retry, compare the call durations and see which branch the agent skipped. Bluefold also supports the OpenAI Agents SDK and OpenTelemetry. Captures save call structure, timing, status and available token counts. Choose **Label task** to add the expected and observed answers.

**Test a real change.** Keep a failed case alongside one that passed. In a source build, open [**Agent → Code**](docs/connect.md#edit-code-with-an-agent) or choose **Edit code** on a saved plan. Review and apply the fix, rerun the original inputs and use **Verify change → Score a new version** to [compare the results](docs/eval.md#walk-through-a-regression). You can also [run a trusted test workflow](docs/eval.md#run-a-workflow) after approving the inputs and repeat count. Use WSL 2 for external workflows on Windows.

**Did the agent really save the item?** In the [SQLite example](examples/verified-save/) for source builds, three runs all return `saved`. One commits the write. Another passes by switching to a weaker check. Open **Regression** to see which change earned a fix and [how to supply evidence](docs/eval.md#did-the-check-change) from your own test harness.

**Diagnose a failure locally.** Open [**Diagnose**](docs/eval.md#automatic-diagnosis) on RF-018. RF-013 passed despite the same pattern of tool errors. Inspect both replies, review a proposed change and check whether the original failure repeats. No agent account is required.

**Reproduce a failure.** Open a regression trace and choose [**Replay & reproduce**](docs/eval.md#replay-and-reproduce-one-case). Compare the first step that changed across saved runs without invoking your agent. In a source build, [run the SQLite test](examples/reproduce-save/) with and without the proposed change. Both runs say `saved`. Only one writes the item. Check the full suite before deciding.

**Investigate retries.** On a regression trace with a suggested change, open **Diagnose → Harness diagnostics → Optimize**. [Review one setting](docs/eval.md#harness-optimization) yourself or ask your agent for a draft. [Try the offline workflow](docs/harness-workflows.md) before using your own test environment.

[Follow a live trace](docs/trace-watch.md) · [Check efficiency and repeatability](examples/agent-eval/README.md) · [Record a decision](docs/eval.md#record-a-decision)

### Catch regressions before merging

Bluefold 0.2.0 includes [`bluefold regression`](docs/regression.md). Check two recorded versions offline or [run it in CI](examples/regression-ci/). The included router improves from 8/10 to 9/10, yet it mistakes “membership” for a shipping request. That new failure blocks the change even with a 90% pass-rate requirement.

From a checkout with this command, try the [example](examples/regression-ci/README.md) in a virtual environment.

```sh
python -m pip install .
cd examples/regression-ci
bluefold regression --baseline baseline.jsonl --candidate candidate.jsonl --policy policy.toml --show-case-ids
```

The command exits with code 1 and identifies T-03. Replace `candidate.jsonl` with `fixed.jsonl` to see 10/10 and exit code 0. Only code 0 passes. In the desktop app, open **Regression → Review report → CLI & CI** for a CI template or an exact local comparison.

### Your agent passed once. Will it pass again?

[Try the refund agent in your browser](https://bluefold-ai.github.io/bluefold/#stability) without installing anything. With **Retry once**, all eight simulated refunds pass on the first run. On the second, the agent reports two refunds as settled after the retry times out. Switch to **Return unknown** and compare the results. [What would you test next?](https://github.com/bluefold-ai/bluefold/issues/1)

**[Reproduce the browser demo offline](docs/eval.md#try-a-fix-offline).** Start a fresh sample project. Before saving a plan, choose **Try a fix → Retry once → Run sample**. Across three runs, 22 of 24 checks pass, but only 6 of 8 cases pass every time. Open **Review report** to see why Bluefold blocks the change and save a Markdown summary. The simulation runs offline on all three platforms.

[Watch the 15-second replay](docs/pictures/refund-replay.gif) · [See the three-run report](site/assets/stability.png)

### From paper to experiment

*Would fewer retries cut costs without losing successful tasks?* Open [**Research → Deep research**](site/assets/research.png) to investigate a question like this with your own assistant.

1. **Find evidence.** Write your own keywords or choose **Plan searches**. Review the terms before searching public papers or your local library. [Save a draft](docs/research.md#resume-work-offline) to resume later.
2. **Check the claims.** Select two to eight sources. Choose **Review sources**, then **Create report** to send the question and selected public summaries to your assistant. [Check each excerpt](docs/research.md#check-the-findings-against-your-own-agent) against the original and mark conflicting evidence. Export the report as Markdown or start a follow-up search.
3. **Test the proposal.** With a project open, choose **Review change**, select a regression case and open the change plan. Set a goal such as a lower cost per pass. Save the plan, run your revised agent and use **Verify** to check that tasks which needed a retry still pass. Reopen the report to see linked plans, decisions and regressions in this project.

You can [read papers](docs/research.md#read-a-paper) and [blog posts](docs/research.md#read-a-blog-post) without an assistant. Select a passage and choose **Add as evidence** to save it under a [research question](docs/research.md#collect-evidence-for-a-question). Link a report to see which changes you tested and which cases regressed.

Open [**Search & compare**](docs/research.md#search-and-compare) to check a claim across papers and posts. Select the passages you want to share and review the citations. You can also [start from a failed task](docs/research.md#start-from-a-failed-case), review an agent’s patch or test a new instruction on the same regression cases.

#### Try a recorded experiment

**[Can five answers beat one?](https://bluefold-ai.github.io/bluefold/paper/)** Try the idea behind [self-consistency](https://arxiv.org/abs/2203.11171v4) on 16 math problems. Your browser replays recorded Qwen2.5 1.5B Instruct answers. Change the vote size, inspect a question and save the report. No account or model download required.

[![Bluefold compares greedy decoding and a five-sample vote on the same math problems](site/paper/share.png)](https://bluefold-ai.github.io/bluefold/paper/)

The vote improved exact matches from **3/16 to 8/16** at **4.9×** the token use. Four of the five fixes started with an unparsed answer. [Inspect the one numerical correction](https://bluefold-ai.github.io/bluefold/paper/?k=5&q=Q02) or [replay the study in Bluefold](examples/paper-to-experiment/README.md). [Watch the walkthrough](https://bluefold-ai.github.io/bluefold/paper/walkthrough.mp4).

**Have a GPU server?** [Run the 16 questions remotely](examples/paper-to-experiment/README.md#run-on-a-remote-gpu) and choose **Load recording** in the browser demo. You can inspect the results without uploading the file.

## How it works

**One project, three workspaces.** Use the switcher at the top of the sidebar to move between **Agent**, **Post-training** and **Inference**. Open [**Experiments**](docs/desktop.md#experiments) from any workspace to find a plan, reopen a retest, review a training run or compare versions. Pinned and archived entries stay with the project.

Start in **Agent** to investigate a failure. **Home** brings back your planned change or last result. Expand **Evidence** for logs, comparisons and [decision history](docs/eval.md#record-a-decision).

| Stage | What to do |
| --- | --- |
| **Evaluate** | Compare answers on matched tasks. Check [latency, cost, and repeatability](docs/eval.md#evaluate-an-agent-under-limits). |
| **Diagnose** | [Explore findings in Monitor](docs/eval.md#understand-your-traces) or [ask your own agent](docs/eval.md#ask-your-own-agent) to identify patterns across recent traces. |
| **Improve** | [Compare two prompts](docs/eval.md#compare-two-prompts) or [plan a change](docs/eval.md#plan-and-verify-a-change) to a tool, memory, workflow, or model. Link a [research report](docs/research.md#deep-research) or [fine-tune on separate examples](docs/eval.md#send-corrections-to-train). |
| **Verify** | Check for regressions and bring back results from your test environment. [Check a suite goal](docs/eval.md#check-a-suite-goal) for pass rate, P95 duration, tokens per pass, or cost per pass. |

### Optimize inference

**How many samples do you need?** [Compare three, five, and seven samples](https://bluefold-ai.github.io/bluefold/labs/#voting) from the same Qwen recording. Three used 10,273 tokens and five used 17,220. Both scored 8/16. When we reversed each vote’s sample order, the scores changed to 5/16 and 10/16 because the first tied answer wins.

**How many correct answers arrive on time?** Select **2 s** in the [refund demo](https://bluefold-ai.github.io/bluefold/#example). The gain from 6/8 to 7/8 disappears. Both versions answer only 4/8 correctly within the deadline. To try this on desktop, expand **Scoring rules**, set **Deadline (s)** to **2** and choose **Apply**.

With your own results, [compare P95 latency, tokens, and cost per pass](docs/eval.md#read-the-measurements). Failed attempts count toward the cost.

#### Inference workspace

**Compare recorded results.** [Import two versions](docs/desktop.md#compare-inference-results) to compare answers and timing without sending new requests. Choose **Save comparison** to keep the measurements alongside your experiment.

**Test a serving change.** Choose [**Inference → New benchmark**](docs/desktop.md#benchmark-a-model-server). [Benchmark two endpoints](https://bluefold-ai.github.io/bluefold/llm-inference-benchmark/) with identical prompts. You can also test a [remote GPU over SSH](docs/remote-gpu.md#run-an-inference-benchmark). Review the prompts and request count before sending. Inspect newly failing answers alongside P95 latency, throughput, and estimated cost per pass.

**Find a serving configuration.** [**Inference → Optimize inference**](docs/remote-gpu.md#optimize-inference) tests several concurrency levels against the same baseline. [Inspect the results](site/assets/inference.png) for throughput, first-token latency, and new failures. Adjust your quality or latency limits locally to see which tested settings qualify without sending the requests again.

### Work manually or with your own agent

Use [Codex, Claude Code or a local model](#your-agent-your-own-sign-in). You can also [connect a remote GPU](docs/remote-gpu.md).

Open [Settings](docs/desktop.md#settings) from the bottom of the sidebar or press **⌘,** or **Ctrl+,** to choose fonts, a theme, an agent and workflow defaults.

Use **Manual** for local checks. After a local training run finishes, **Post-training → Plan runs** offers **Fixed plan**. Use **Post-training → Watch** to follow logs, including jobs you started elsewhere.

On **Home**, choose **Agent** to **Analyze traces** or **Find research**. On Windows, first choose **Bluefold → Restart with WSL 2**. Try “How often did tasks fail even when the runtime reported success?” Preview the request and approve what goes to the selected agent. Review its evidence and edit the proposed change before saving. Use the picker beside the send button to select an assistant for this task. Click the [Usage](#choose-a-model-and-check-your-usage) icon beside **Settings** for plan limits and token counts. [See what your agent receives](#your-agent-your-own-sign-in).

![Choosing a reviewer for one sample trace with model, effort and simulated plan limits](docs/pictures/switch-agent.png)

Bluefold sends no telemetry. You can [work offline](#without-internet) once your tools and models are installed.

### Try fine-tuning

**Inspect a run without a GPU.** Choose **Home → Analyze training → Explore example**. Start in **Post-training**. In this [simulated run](site/assets/training.png), validation loss starts rising after step 60 while training loss keeps falling. [Check for overfitting](https://bluefold-ai.github.io/bluefold/llm-fine-tuning/) before deciding whether to try a shorter run.

**Did training help?** [Check your training data](docs/post-training.md#check-data-before-training) before starting SFT or DPO. After training, choose [**Compare runs**](docs/post-training.md#compare-practice-answers). A model going from 30/40 to 34/40 may have fixed five answers and broken one. Inspect that regression, then save a decision in **Experiments** before spending a held-out test.

**Try one change.** [Open your own logs](docs/post-training.md#open-your-own-run) to inspect the recipe and replay the metrics. For eligible local Bluefold runs, choose **Plan a trial** or edit a suggestion in **Review trial**. Create a draft with one changed setting. Start training separately and compare both runs on the same practice questions. For external runs, copy the experiment plan to your trainer.

On Apple silicon, Linux, or [WSL 2](docs/desktop.md#train-with-wsl-2), start an empty project. Open **Post-training**, then choose **Runs → Train on the sample**. Bluefold installs a training tool and downloads a small model (272 MB) to sort fictional messages to a shop. On an M4 Pro, MLX-LM and the model took about 0.8 GB in total and training took about 40 seconds.

**Can the model handle unfamiliar wording?** [Mask the product names](https://bluefold-ai.github.io/bluefold/labs/template-overlap/?row=2) in the sample. All 17 sentence patterns in the test set appear among the 20 training patterns. In one trial, the model classified all 40 test messages correctly but only 13 of 20 reworded messages.

### Command line

For a separate terminal installation, use [uv](https://docs.astral.sh/uv/getting-started/installation/) with the [release wheel](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.0/bluefold-0.2.0-py3-none-any.whl) or install the tagged source with Git as shown below. The desktop app does not require this step. If you already installed Bluefold with uv, use `uv tool install --reinstall` in the command below.

```sh
uv tool install git+https://github.com/bluefold-ai/bluefold.git@v0.2.0
bluefold
```

The command opens the local interface in your browser. To train from the terminal instead, run these commands in a new project folder on a training-capable system. Wait for each run to finish and replace `RUN` with the ID you choose for the final check.

```sh
bluefold sample --start
bluefold watch run-0001
bluefold improve run-0001 --runs 3
bluefold verdict RUN --yes             # uses the held-out test questions once
```

With your own examples in one file (OpenAI messages, ShareGPT, Alpaca, CSV, Label Studio, Argilla and others):

```sh
bluefold split examples.jsonl          # makes the three files and prints the next command
```

Every command after it prints the next one, too, up to the last check.

## Your agent, your own sign-in

**Connect an agent** lets you import local sessions or [capture a new run](docs/connect.md) for evaluation. Choose the reviewer separately from the agent being evaluated. You can inspect a Codex session yourself or ask Claude Code to review a summary.

Sign in through your agent’s own program. In **Settings → Agents**, choose a default program or model server, model and reasoning effort. Choose **No agent** to clear the default. You can also start without a default and choose a reviewer when you need one.

The picker beside a request changes the recipient for that task. Choose **Set as default** to save the selection locally for new tasks. Running jobs keep their original settings.

After a local training run finishes, **Post-training → Plan runs** starts with **Fixed plan**. Choose **Use agent** to have the selected agent propose the next run. In **Research**, choose **Use agent** to ask for keywords or a [reading guide](docs/research.md).

For [trace analysis](docs/eval.md#ask-your-own-agent), preview your question and the redacted summary of up to 100 recent executions. Sign-in and model discovery may contact your configured providers.

Write a prompt locally or [ask an agent for a draft](docs/eval.md#compare-two-prompts). A draft request includes your goal, optional current instruction and structural evidence from the case. Running the experiment needs separate approval. Bluefold sends the same inputs twice, once per instruction, for up to 12 cases. [Test prompt](docs/eval.md#test-a-prompt) sends only the proposed instruction and inputs in one request. Bluefold keeps reference answers and prior responses out of both tests.

| Agent | You need | Sign in with | Tested for training plans |
| --- | --- | --- | --- |
| Fixed plan | nothing | | yes |
| Claude Code | a Claude Pro, Max or Team plan, or an API key | `claude auth login` | yes |
| Codex | a ChatGPT plan, or an API key | `codex login` | yes |
| Cursor | a Cursor plan | `cursor-agent login` | yes |
| Antigravity | a Google account, Google AI Pro or Ultra | `agy login` | no |
| Gemini CLI | Gemini Code Assist Standard or Enterprise, or an API key | `gemini` | no |
| Ollama | a model you downloaded with it | | yes |
| llama.cpp | a model you downloaded | | yes |
| LM Studio | a model you downloaded | | no |
| Remote GPU server | [Add a model server](docs/remote-gpu.md) in **Inference → Model servers** | Optional key from an environment variable | no |
| Any other program or OpenAI-compatible server | a line in `~/.bluefold/agents.json` | | no |

```sh
bluefold agents                        # which ones are here, and who pays
bluefold agents test claude
bluefold agents models claude          # its models, and the effort each one offers
bluefold agents usage claude           # how much of your plan is used
bluefold improve run-0001 --agent claude --goal "It mixes up billing and account questions"
bluefold improve run-0001 --agent claude --model claude-haiku-5-5 --effort low
```

[Training loss chart](docs/pictures/run.png) · [Fixed-plan results](docs/pictures/improve.png) from an earlier desktop build.

In this example, the offline fixed plan trained for a second epoch. The practice score rose from 29/40 to 40/40. The held-out test questions were untouched.

Bluefold starts the program you installed, exactly as its maker ships it, and that program uses the sign-in you made there. The agent switcher does not ask for or store a password or access token. The questions count towards your own plan, and the terms of that plan apply. For a team or a service that runs without you, use an API key.

**For training plans, the agent gets** the settings, the losses, how many answers were right, how the runs ended, the names of the tool and the base model, and the goal you typed. Practice questions with their answers and your system prompt only when you allow a number of them. Test questions never. When a tool fails, the agent learns what kind of error it was, and the words of the error stay with you, because they can hold a path or a piece of a row. The window shows the first message before anything is sent, and the exact text of every message is kept in your project.

**Code edits.** The selected provider receives your approved instructions, relative filenames and full text of the selected files. Review the preview for secrets. Bluefold computes the diff and writes files only after you choose **Apply changes**.

**Agent access.** Bluefold starts each CLI session in an empty folder and disables tools where the program allows. On macOS it also tries to block access to your project. Use only programs you trust. For training, the agent proposes numbers within fixed limits and Bluefold starts the runs. You set how many runs and how many minutes at most.

### Choose a model and check your usage

The task picker lists supported models and effort levels. Click the **Usage** icon beside **Settings** to check saved plan limits and reset times without leaving your work. Switching accounts in the popover leaves your task and default agent unchanged. If the list is empty, choose **Find agents**. Refresh the selected account for a new reading.

| Agent | Models | Effort | Plan usage |
| --- | --- | --- | --- |
| Claude Code, Codex | listed | yes | yes |
| Cursor | listed | part of the model | not reported by its CLI. Bluefold links to your account page |
| Antigravity | listed, not tested | part of the model | from version 1.5.22, not tested |
| Gemini CLI | type the ID | no | not reported |
| Ollama, LM Studio, llama.cpp | listed | no | no plan to use up |

Bluefold never reads your sign-in to get these numbers, and no request goes to a model. It keeps the last answer on this computer and shows it at once. It asks again when you choose an agent or open a form for a request, but only if the usage is older than five minutes or the models are older than a day. After each request it checks the usage. It does not ask when you start the app.

Plan limits include other apps on the account. In the same popover, open [**Project usage**](docs/desktop.md#usage) for token and cost totals with reporting coverage, or **Request history** for assistant calls across projects on this computer over 7, 30 or 90 days. Bluefold does not infer a provider bill from token counts.

## Without internet

Training, planning with the fixed plan or a model on your computer, the last check, comparing, watching and the window all work without internet. These are the only times when Bluefold goes online:

| When | Where to | What is sent |
| --- | --- | --- |
| You check for desktop updates or enable daily checks | GitHub | A request for the latest stable release and its signed manifest. Selecting **Download** (or **Update** in earlier versions) requests the appropriate file. |
| You install a tool | PyPI, and GitHub if a matching Python is missing | the names of the packages |
| You [run a local app](docs/connect.md) | Your package index and services the app uses | Missing tracing package names if downloads are enabled. Your app controls its own outbound requests. |
| You download a model | Hugging Face, or the address in `HF_ENDPOINT` | the model's name, and the Hugging Face login of this computer if there is one |
| You test or use a remote GPU profile | Your model endpoint, including through an SSH tunnel | A connection test or the prompt and inputs for the requested task. The paper recorder sends the questions and a worked example. |
| You start an agent that runs in the cloud | its maker, through its own program | training summaries for plans or [post-training reviews](docs/post-training.md#optional-agent-review), setup summaries, trace analyses, prompt tests with task inputs, or research questions and selected [public paper or blog summaries](docs/research.md#deep-research) |
| You search or look up a paper | arXiv, with Hugging Face Papers as a fallback | the search keywords or arXiv ID |
| You load or refresh the latest papers and posts | Hugging Face Papers and [the public feeds of 23 blogs](docs/research.md#follow-papers-and-blogs) | the version of Bluefold |
| You read a paper’s PDF or a blog post, or follow an original link | arXiv, or the blog and the servers of its pictures | the arXiv ID or the address of the post, through Bluefold for reading or your browser for a link |
| You check available assistants in Settings, a task picker or **Usage → Find agents** | your programs and configured model servers | sign-in and model availability requests |
| You choose an agent, open a form for a request, send the request, refresh the usage, or run `bluefold agents models` or `usage` | its maker, through its own program | a request for its list of models and the usage of your plan. Nothing from your project |
| You train on a computer of your own | that computer, with SSH | the run's folder with your training and practice rows, and the test questions for the last check. That computer then gets the tool and the model itself |

Bluefold asks its training and evaluation tools to stay offline and to report nothing home. Your own apps and workflows control their network access. Commands for services such as Weights & Biases are only shown. Nothing happens until you run them yourself.

For a computer that never has internet, make a kit on one of the same kind that does:

```sh
bluefold pack /Volumes/USB/bluefold-kit --tool mlx-lm --model HuggingFaceTB/SmolLM2-135M-Instruct
```

Then copy the folder over and run `sh install.sh` in it. It needs no internet, no Python and no uv there. A drive formatted as FAT32 cannot hold files over 4 GB. exFAT can. ms-swift cannot go into a kit, because some of its packages exist only as source code. Once installed, it works without internet like the others.

## A graphics card of your own

[Connect a remote model for inference](docs/remote-gpu.md) in **Inference → Model servers**. For training, use **Resources → Computers** and select the SSH host when you create a run.

```sh
bluefold computers add mybox me@192.168.1.20
bluefold new --train train.jsonl --practice practice.jsonl --test test.jsonl --model NAME --on mybox
bluefold run run-0001 --on mybox
```

That computer is a Mac, or runs Linux and has an NVIDIA card. It needs uv, and an SSH key that works without a password. Bluefold copies the job there, trains it with the tool you chose, and brings back what was trained. If the connection breaks, the training goes on, and Bluefold picks it up again.

Cards from before the RTX 30 and A10, such as the T4, V100 and RTX 20, train in float16, and the run says so. They need more memory for the same model, and only TRL jobs do this. Jobs of LlamaFactory, ms-swift and Unsloth stop there before the first step and tell you.

## Tools

Bluefold runs TRL, LlamaFactory, ms-swift, and MLX-LM in separate environments with pinned packages. For Axolotl and Unsloth, export a job to run on an NVIDIA computer. After training, merge the adapter into a model for local use or [serve it to evaluation tools](docs/api.md#the-address-for-other-tools).

The table covers all platforms combined. Available actions depend on your operating system and hardware. See **Resources → Tools** or run `bluefold tools show NAME` for details.

| | Train | Evaluate | Watch | Data | Serve |
| --- | --- | --- | --- | --- | --- |
| **Runs** | TRL, LlamaFactory, ms-swift, MLX-LM | | | | |
| **Exports a job** | Axolotl, Unsloth | | | | |
| **Tests your runs** | | lm-eval, Inspect, promptfoo, EvalScope | | | |
| **Reads its results** | | DeepEval, NeMo Gym | | | |
| **Reads its logs** | verl, OpenRLHF, NeMo RL, Grad | | TensorBoard, MLflow, Trackio | | |
| **Shows your runs** | | | Weights & Biases, Aim, SwanLab | | |
| **Reads its files** | | | | Label Studio, Argilla, distilabel | |
| **Serves your runs** | | | | | Ollama, llama.cpp, LM Studio, vLLM, SGLang |
| **Listed only** | verifiers | lighteval | | | |

Methods today, all with LoRA: SFT with every training tool, and DPO with TRL, LlamaFactory and ms-swift. Run reinforcement learning, including GRPO, outside Bluefold. You can plan the experiment here and import results for comparison.

On a Mac with Apple silicon and macOS 15 or later, MLX-LM takes the least space and is the quickest to install. TRL is the one we know best, also on NVIDIA cards. Choose LlamaFactory or ms-swift if you work with it already. With the same rows and settings, both ended close to TRL in our tests: almost the same loss, and at most two of 40 answers apart.

## Tested and not tested

Tested on one Mac with an M4 Pro and macOS 15.5:

- Training with TRL, LlamaFactory, ms-swift and MLX-LM, up to a model with 0.6 billion parameters. `checks/real.py` compares what each of them trained on with the text that is used for answers. It is the same.
- The steps of an Unsloth job, on the Mac's processor. That shows they work, and nothing about its speed on a card.
- The whole way with the network switched off, with MLX-LM and with LlamaFactory: install from a kit, train, plan, check, ask, make one model, and open the window. `checks/offline.py` repeats it.
- Questioning a run with lm-eval, Inspect, promptfoo and EvalScope. All four counted the same number of right answers as Bluefold.
- Training on another computer, with TRL, LlamaFactory and ms-swift: over a real SSH connection, though back to the same Mac, with the connection cut once on the way. `checks/ssh.py` repeats it.
- Serving a run of SmolLM2 135M in Ollama, llama.cpp and MLX-LM. All 40 practice answers were the same as in Bluefold. `checks/serving.py` repeats it.
- Planning runs with a small model in Ollama and in llama.cpp.
- Planning with Claude Code, Codex and Cursor. Each was given a first run that was far too short, with 9 of 40 practice answers right, and each needed one run of its own to reach 39 or 40.
- Logs written by TensorBoard, MLflow and Trackio, results written by DeepEval, and records written by Argilla.

Tested on NVIDIA cards under Linux, with a model of 135 million parameters. These were job folders with the same packages and settings as Bluefold's, copied there and started with `bash run.sh`. Bluefold itself was not there.

- On an A10, TRL and Axolotl with SFT. Each then answered 33 of 33 practice questions and 160 of 160 test questions right.
- On a T4, which has to train in float16, TRL with SFT. The result was the same.
- On an A10, TRL with DPO. It trained to its end, and its answers were still wrong after 66 steps.

Not tested yet:

- **A connected computer with an NVIDIA card.** The way over SSH was only tried with a Mac at the other end.
- **LlamaFactory, ms-swift and Unsloth on an NVIDIA card**, and Axolotl on cards from before the RTX 30 and A10.
- **Training that Bluefold starts on Linux.** It installs there, and its own test suite passes with Python 3.11 and 3.14.
- **Models over 0.6 billion parameters.**
- Antigravity, Gemini CLI and LM Studio as planners, and vLLM, SGLang and LM Studio with a finished model. The commands come from their documentation.
- Logs of verl, OpenRLHF and NeMo RL from a real run. We read the formats in their source code.
- **GPU training inside WSL 2.** The Windows app can start the Linux backend, but GPU access depends on your distribution and drivers.

If something here does not work for you, please open an issue. The output of the command with `--json` helps, and it holds no examples of yours unless you asked for them.

## Where things are

- **Your project** is a normal folder. `history.jsonl` holds what happened and is only ever added to, `runs/` has a folder for each run, `improve/` every message to an agent, `models/` the whole models you made.
- **`~/.bluefold`** holds your research library, drafts, reports and reading progress, your agent preference, what each agent last reported about its models and your plan, the count of Bluefold’s requests, the tools, the models you downloaded, and the key for other programs on this computer. Set `BLUEFOLD_HOME` to put it elsewhere.
- **The interface** connects to a service on this computer only. The desktop app requests a free local port. The browser interface started by the CLI defaults to port 4680. Each new service generates a fresh session key.

Uninstall the desktop app with your operating system, or use `uv tool uninstall bluefold` for a CLI installation. Keep your projects and `~/.bluefold` if you plan to use them again. See [where the desktop app stores files](docs/desktop.md#local-files).

## Long-term vision

*An agent that builds better AI.*

Today you choose the experiment and decide what to keep. Our goal is for Bluefold to use the failures and decisions in your project to recommend where to intervene next, from a tool’s retry policy to a training recipe or a model server setting. Each recommendation should come with a way to test it on your tasks.

## Community

[Find a project](https://bluefold-ai.github.io/bluefold/community/) · [Pick a first issue](https://github.com/bluefold-ai/bluefold/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22) · [Start on GitHub](https://github.com/bluefold-ai/bluefold/issues/4) · [Community roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md)

Help us catch changes that look good on a scorecard but fail in practice. These questions use recorded or synthetic data. You can contribute a counterexample before writing any code.

| Open review | What you can try |
| --- | --- |
| [Which ties affect a release decision?](https://github.com/bluefold-ai/bluefold/issues/7) | [Replay Q08](https://bluefold-ai.github.io/bluefold/paper/?k=3&q=Q08#order). Reverse the same three answers and compare with Q05, where both winners are wrong. |
| [Can traces share a span ID safely?](https://github.com/bluefold-ai/bluefold/issues/8) | Sketch two OTLP traces. Show how you would keep their token counts and parent links separate in a batch preview. |
| [Should a truncated answer get a vote?](https://github.com/bluefold-ai/bluefold/issues/9) | Use three simulated server responses to decide what evidence a replay needs to preserve. |

Prefer a smaller task? [Review a refund decision](https://github.com/bluefold-ai/bluefold/issues/1), [share a synthetic failure](https://github.com/bluefold-ai/bluefold/issues/new?template=case.yml), [propose an experiment](https://github.com/bluefold-ai/bluefold/issues/new?template=experiment.yml) or [report a hardware test](https://github.com/bluefold-ai/bluefold/issues/new?template=compatibility.yml).

**Interested in reviewing changes?** Choose [one of six areas](MAINTAINERS.md#areas) and [offer a review](https://github.com/bluefold-ai/bluefold/issues/new?template=review.yml). Start with one case. If you want to stay involved, help choose the next regression test or look after a specific integration.

## Work on it

See the [Python API](docs/api.md), [design notes](docs/design.md) and [how to review or maintain an area](CONTRIBUTING.md#from-a-first-pull-request-to-reviewing-changes). [Report a bug](https://github.com/bluefold-ai/bluefold/issues/new?template=bug.yml) or [report a vulnerability privately](SECURITY.md).

## Licence

[Apache License 2.0](LICENSE). The window contains work of others, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The tools and models that Bluefold installs come from their makers and keep their own licences.

The names of the tools and agents belong to their owners. Bluefold is not made or endorsed by any of them.
