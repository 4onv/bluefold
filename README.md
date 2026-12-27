# Bluefold

**Build better agents and models.** Turn failures into tests, compare fixes and catch regressions in an open-source desktop app for macOS, Windows and Linux.

[Download Bluefold](https://bluefold-ai.github.io/bluefold/#download) · [Website](https://bluefold-ai.github.io/bluefold/) · [Start in the app](#start) · [Explore the tools](#tools) · [Python API](docs/api.md) · [Community](#community)

**15-second demo** · The refund agent passed all 8 cases on its first run. Two failed on the next. [Try it in your browser](https://bluefold-ai.github.io/bluefold/#stability).

<a href="https://bluefold-ai.github.io/bluefold/#stability">
  <picture>
    <source media="(prefers-reduced-motion: reduce)" srcset="site/assets/stability.png">
    <img src="docs/pictures/refund-replay.gif" width="800" alt="Bluefold tests a retry on eight simulated refunds. RF-013 and RF-018 fail on the second run, so the review blocks the change.">
  </picture>
</a>

## Turn failures into tests

In the sample project, a refund agent reports success after both lookups fail. A new rule fixes two cases but breaks one that used to pass. The score rises from **6/8 to 7/8**. [Can you spot the regression?](https://bluefold-ai.github.io/bluefold/#example)

| What you keep | How it helps next time |
| --- | --- |
| [Failure cases](docs/eval.md#connect-an-agent) | Revisit the exact tool calls and answers that led to a mistake. |
| [Harness diagnostics](docs/eval.md#harness-diagnostics) | [Test one change](docs/eval.md#harness-optimization) to tool use, retries, context, delegation or instructions on the same tasks. |
| [Evaluation sets](docs/eval.md#keep-a-regression-suite) | Rerun the same tasks after each change. Compare [pass rate, latency and cost per pass](docs/eval.md#check-a-suite-goal). |
| [Improvement history](docs/eval.md#record-a-decision) | Review the results and why you kept, revised or reverted a change. Start the next experiment from a regression. |

[Compare two prompts](docs/eval.md#compare-two-prompts), [try an idea from a paper](https://bluefold-ai.github.io/bluefold/paper/) or [fine-tune a model](#try-fine-tuning).

## Download Bluefold 0.1.4

**On 0.0.1–0.1.3?** Choose **Bluefold → Check for Updates… → Update**. After restarting, [import your agent’s results](docs/eval.md#start-with-your-own-results) or [test a harness change](docs/eval.md#harness-optimization).

**On 0.2.0–0.6.0?** We reset the version number. [Install 0.1.4 manually once](docs/desktop.md#updating-bluefold) to resume in-app updates.

| Platform | Installer |
| --- | --- |
| macOS | [Apple silicon](https://github.com/bluefold-ai/bluefold/releases/download/v0.1.4/Bluefold-0.1.4-mac-arm64.dmg) · [Intel](https://github.com/bluefold-ai/bluefold/releases/download/v0.1.4/Bluefold-0.1.4-mac-x64.dmg) |
| Windows x64 | [Installer](https://github.com/bluefold-ai/bluefold/releases/download/v0.1.4/Bluefold-0.1.4-win-x64.exe) |
| Linux x64 | [AppImage](https://github.com/bluefold-ai/bluefold/releases/download/v0.1.4/Bluefold-0.1.4-linux-x64.AppImage) · [Debian / Ubuntu](https://github.com/bluefold-ai/bluefold/releases/download/v0.1.4/Bluefold-0.1.4-linux-x64.deb) |

[Desktop setup](docs/desktop.md) · [In-app updates](docs/desktop.md#updating-bluefold) · [Python wheel](https://github.com/bluefold-ai/bluefold/releases/download/v0.1.4/bluefold-0.1.4-py3-none-any.whl) · [SHA256SUMS](https://github.com/bluefold-ai/bluefold/releases/download/v0.1.4/SHA256SUMS) · [Release notes](https://github.com/bluefold-ai/bluefold/releases/tag/v0.1.4)

Each installer includes Python and uv. Download training tools and model weights when you need them. The Mac app is ad hoc signed without Apple notarization. The Windows installer is unsigned. If your system blocks installation, keep its protections in place and use the [command line](#command-line) where permitted.

Windows supports local evaluation in native mode. For agent calls and training on Windows, use [WSL 2](docs/desktop.md#train-with-wsl-2). Local training on macOS requires Apple silicon. See [tested configurations and limitations](#tested-and-not-tested).

## Start

### Test your own agent

**Have results from your own test harness?** Choose **Home → Import agent results**. Start with [these three tasks](examples/agent-eval/baseline.jsonl), open the first failure and compare it with a passing task. [Follow the walkthrough](docs/eval.md#start-with-your-own-results) to catch a regression even when the score goes up.

[Configure a test workflow](docs/eval.md#run-a-workflow). Approve the inputs and repeat count before anything runs. Use a test environment where calls can safely be repeated. On Windows, use WSL 2 for external workflows.

**Can you remove a retry without losing a correct answer?** Open **Diagnose → Harness diagnostics → Optimize** on a regression case. [Review one setting](docs/eval.md#harness-optimization) yourself or draft it with your agent. The [offline workflow example](docs/harness-workflows.md) shows how a higher overall score can hide a broken case.

**Have a Codex or Claude Code session on this computer?** Choose **Home → Connect an agent**, select the source and click **Find sessions**. Pick a project, preview the steps and import up to 12 sessions. [See the supported locations and limits](docs/eval.md#connect-an-agent).

Open **Monitor** to spot failed tool calls and unusually slow runs. Select a finding to inspect a trace. If the task is unverified, choose **Label task** and record the expected and observed answers. [These checks run locally](docs/eval.md#understand-your-traces) without an agent account.

**Compare two versions.** In a separate exercise, [compare versions 1.7 and 1.8 in your browser](https://bluefold-ai.github.io/bluefold/#example) or follow these steps offline to find the regression behind a higher score.

1. On a fresh **Home** screen, choose **Open sample project**. Bluefold opens **RF-018** from version **1.7** in a separate project. Both lookups failed, yet the agent reported the refund as settled.
2. Select **Plan a change** and choose **Prompt**. Enter “Report unknown when neither lookup returns a receipt.” With **Correctness** selected, choose **Set a suite goal**, enter **85** for **Minimum pass rate (%)**, then choose **Save change**.
3. Choose **Verify change**. Version **1.8** improves from **6/8 to 7/8** (87.5%). Why does Bluefold show **Suite goal missed**? A suite goal also requires every previous pass to stay a pass.
4. Expand **Scoring rules**, set **Deadline (s)** to **2** and choose **Apply**. Both versions get **4/8** right in time. The corrected answer for **RF-018** arrived after 2.75 seconds.
5. Choose **Investigate RF-012** to see what broke. The new version says `unknown` even though the receipt confirms settlement.

The original 1.7 and 1.8 sample results were recorded in advance. To run a fresh test, open [**Improve → Prompt experiment**](docs/eval.md#compare-two-prompts) on a regression case. Write a new instruction or ask your agent to draft one. After you approve both messages, Bluefold sends the same tasks with each instruction and shows which answers improved or got worse.

To check tool use or execution costs, [run the full agent](docs/eval.md#keep-a-regression-suite) in your test environment. Record **Keep**, **Revise**, or **Revert** with your reasoning.

![Bluefold flags a regression on RF-012 even though the new agent passes seven of eight cases](site/assets/verify.png)

[Inspect the traces](docs/eval.md#try-an-investigation) · [Test cost and repeatability](examples/agent-eval/README.md) · [Follow a live trace](docs/trace-watch.md)

### Your agent passed once. Will it pass again?

[Try the refund agent in your browser](https://bluefold-ai.github.io/bluefold/#stability) without installing anything. With **Retry once**, all eight simulated refunds pass on the first run. On the second, the agent reports two refunds as settled after the retry times out. Switch to **Return unknown** and compare the results. [What would you test next?](https://github.com/bluefold-ai/bluefold/issues/1)

**[Reproduce the browser demo offline](docs/eval.md#try-a-fix-offline).** Choose **Open sample project → Try a fix → Retry once → Run sample**. Across three runs, 22 of 24 checks pass, but only 6 of 8 cases pass every time. Open **Review report** to see why Bluefold blocks the change and save a Markdown summary. The simulation runs offline on all three platforms.

![Two inconsistent cases across three simulated refund runs](site/assets/stability.png)

### From paper to experiment

**[Can five answers beat one?](https://bluefold-ai.github.io/bluefold/paper/)** Try the idea behind [self-consistency](https://arxiv.org/abs/2203.11171v4) on 16 math problems. Your browser replays recorded Qwen2.5 1.5B Instruct answers. Change the vote size, inspect a question and save the report. No account or model download required.

[![Bluefold compares greedy decoding and a five-sample vote on the same math problems](site/paper/share.png)](https://bluefold-ai.github.io/bluefold/paper/)

The vote improved exact matches from **3/16 to 8/16** at **4.9×** the token use. Four of the five fixes started with an unparsed answer. [Inspect the one numerical correction](https://bluefold-ai.github.io/bluefold/paper/?k=5&q=Q02) or [replay the study in Bluefold](examples/paper-to-experiment/README.md). [Watch the walkthrough](https://bluefold-ai.github.io/bluefold/paper/walkthrough.mp4).

**Have a GPU server?** [Run the 16 questions remotely](examples/paper-to-experiment/README.md#run-on-a-remote-gpu) and choose **Load recording** in the browser demo. You can inspect the results without uploading the file.

**Explore a research question.** In **Research**, [load the latest papers and blog posts](docs/research.md#follow-papers-and-blogs) by topic, search by keyword, or look up an arXiv ID. Read [PDFs](docs/research.md#read-a-paper) and [blog posts](docs/research.md#read-a-blog-post) in the window. Save a paper and record one hypothesis in your notes. With **Use agent** enabled, you can ask for a proposed experiment based on the abstract. Check the original paper before you [design the comparison](docs/research.md#from-a-paper-to-an-experiment).

## How it works

The sidebar shows four steps under **Improvement**. Expand **Evidence** to inspect logs and compare versions, **Train** for model runs or **Workspace** for tools and connections.

| Stage | What to do |
| --- | --- |
| **Evaluate** | Compare answers on matched tasks. Check [latency, cost, and repeatability](docs/eval.md#evaluate-an-agent-under-limits). |
| **Diagnose** | [Explore findings in Monitor](docs/eval.md#understand-your-traces) or [ask your own agent](docs/eval.md#ask-your-own-agent) to identify patterns across recent traces. |
| **Improve** | [Compare two prompts](docs/eval.md#compare-two-prompts) or [plan a change](docs/eval.md#plan-and-verify-a-change) to a tool, memory, workflow, or model. Attach a [saved paper](docs/research.md) or [fine-tune on separate examples](docs/eval.md#send-corrections-to-train). |
| **Verify** | Check for regressions and bring back results from your test environment. [Check a suite goal](docs/eval.md#check-a-suite-goal) for pass rate, P95 duration, tokens per pass, or cost per pass. |

### Work manually or with your own agent

Use [Codex, Claude Code or a local model](#your-agent-your-own-sign-in). You can also [connect a remote GPU](docs/remote-gpu.md).

Open [Settings](docs/desktop.md#settings) with the toolbar gear, **⌘,** or **Ctrl+,** to choose fonts, a theme, an agent and workflow defaults.

On **Home**, choose **Manual** to work without an agent. In **Train → Plan runs**, **Fixed plan** tries training settings locally. Use **Watch** to follow logs, including jobs you started elsewhere.

Choose **Agent** to **Analyze traces** or **Find research** in plain English. Try “How often did tasks fail even when the runtime reported success?” Preview the request and approve what goes to the selected agent. Review its evidence and edit the proposed change before saving. The **Agent** menu in the toolbar sets the model and shows [how much of your plan is used](#choose-a-model-and-check-your-usage). [See what your agent receives](#your-agent-your-own-sign-in).

![The agent menu in a sample Eval trace with a model, an effort level and example plan limits](docs/pictures/switch-agent.png)

Bluefold sends no telemetry. You can [work offline](#without-internet) once your tools and models are installed.

### Try fine-tuning

On Apple silicon, Linux, or [WSL 2](docs/desktop.md#train-with-wsl-2), choose **Train → Runs → Train on the sample** in an empty project. Bluefold installs a training tool and downloads a small model (272 MB) to sort fictional messages to a shop. On an M4 Pro, MLX-LM and the model took about 0.8 GB in total and training took about 40 seconds.

All sample messages follow the same 20 patterns. In one trial the model got all 40 test questions right, but only 13 of 20 reworded messages. Use the sample to learn the workflow.

### Command line

For a separate terminal installation, use [uv](https://docs.astral.sh/uv/getting-started/installation/) with the [release wheel](https://github.com/bluefold-ai/bluefold/releases/download/v0.1.4/bluefold-0.1.4-py3-none-any.whl) or install the tagged source with Git as shown below. The desktop app does not require this step. If you already installed Bluefold with uv, use `uv tool install --reinstall` in the command below.

```sh
uv tool install git+https://github.com/bluefold-ai/bluefold.git@v0.1.4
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

**Connect an agent** reads local session files for evaluation. The toolbar selects the assistant you ask for help. You can inspect a Codex session yourself or ask Claude Code to review a summary.

Sign in through the agent’s own program. Open **Agent** in the toolbar and choose the program or model server you want to use. Open the same menu under its new name to switch agents or choose **No agent** to clear the preference. Bluefold saves the agent ID with your model and effort locally. The choice applies to future requests. Running jobs keep their original settings.

**Train → Plan runs** starts with **Fixed plan**. Choose **Use agent** to have the selected agent propose the next run. In **Research**, choose **Use agent** to ask for keywords or a [reading guide](docs/research.md).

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
| Remote GPU server | [Add a model server](docs/remote-gpu.md) in **Agents** | Optional key from an environment variable | no |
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

**Agent access.** Bluefold starts each CLI session in an empty folder and disables tools where the program allows. On macOS it also tries to block access to your project. Use only programs you trust. For training, the agent proposes numbers within fixed limits and Bluefold starts the runs. You set how many runs and how many minutes at most.

### Choose a model and check your usage

The agent menu lists the models your agent offers and how much effort each can spend. It shows how much of your plan is used and when each limit resets. These numbers come from the agent’s own program:

| Agent | Models | Effort | Plan usage |
| --- | --- | --- | --- |
| Claude Code, Codex | listed | yes | yes |
| Cursor | listed | part of the model | not reported by its CLI. Bluefold links to your account page |
| Antigravity | listed, not tested | part of the model | from version 1.5.22, not tested |
| Gemini CLI | type the ID | no | not reported |
| Ollama, LM Studio, llama.cpp | listed | no | no plan to use up |

Bluefold never reads your sign-in to get these numbers, and no request goes to a model. It keeps the last answer on this computer and shows it at once. It asks again when you choose an agent, open the agent menu or open a form for a request, but only if the usage is older than five minutes or the models are older than a day. After each request it checks the usage. It does not ask when you start the app.

Next to the plan, Bluefold counts its own requests and their tokens for each agent and model. That count stays on this computer.

## Without internet

Training, planning with the fixed plan or a model on your computer, the last check, comparing, watching and the window all work without internet. These are the only times when Bluefold goes online:

| When | Where to | What is sent |
| --- | --- | --- |
| You check for desktop updates or enable daily checks | GitHub | A request for the latest stable release and its signed manifest. Selecting **Update** requests the appropriate file. |
| You install a tool | PyPI, and GitHub if a matching Python is missing | the names of the packages |
| You download a model | Hugging Face, or the address in `HF_ENDPOINT` | the model's name, and the Hugging Face login of this computer if there is one |
| You test or use a remote GPU profile | Your model endpoint, including through an SSH tunnel | A connection test or the prompt and inputs for the requested task. The paper recorder sends the questions and a worked example. |
| You start an agent that runs in the cloud | its maker, through its own program | training summaries, approved trace reviews or analyses, prompt tests with task inputs, or research questions and [public paper metadata](docs/research.md) |
| You search or look up a paper | arXiv, with Hugging Face Papers as a fallback | the search keywords or arXiv ID |
| You load or refresh the latest papers and posts | Hugging Face Papers and [the public feeds of 23 blogs](docs/research.md#follow-papers-and-blogs) | the version of Bluefold |
| You read a paper’s PDF or a blog post, or follow an original link | arXiv, or the blog and the servers of its pictures | the arXiv ID or the address of the post, through Bluefold for reading or your browser for a link |
| You check available assistants in the agent menu | your programs and configured model servers | sign-in and model availability requests |
| You choose an agent, open the agent menu or a form for a request, send the request, refresh the usage, or run `bluefold agents models` or `usage` | its maker, through its own program | a request for its list of models and the usage of your plan. Nothing from your project |
| You train on a computer of your own | that computer, with SSH | the run's folder with your training and practice rows, and the test questions for the last check. That computer then gets the tool and the model itself |

The training and evaluation tools that Bluefold starts are told to stay offline and to report nothing home. Commands for services such as Weights & Biases are only shown. Nothing happens until you run them yourself.

For a computer that never has internet, make a kit on one of the same kind that does:

```sh
bluefold pack /Volumes/USB/bluefold-kit --tool mlx-lm --model HuggingFaceTB/SmolLM2-135M-Instruct
```

Then copy the folder over and run `sh install.sh` in it. It needs no internet, no Python and no uv there. A drive formatted as FAT32 cannot hold files over 4 GB. exFAT can. ms-swift cannot go into a kit, because some of its packages exist only as source code. Once installed, it works without internet like the others.

## A graphics card of your own

[Connect a remote model for inference](docs/remote-gpu.md) in **Agents**. For training, use **Computers** and select the SSH host when you create a run.

```sh
bluefold computers add mybox me@192.168.1.20
bluefold new --train train.jsonl --practice practice.jsonl --test test.jsonl --model NAME --on mybox
bluefold run run-0001 --on mybox
```

That computer is a Mac, or runs Linux and has an NVIDIA card. It needs uv, and an SSH key that works without a password. Bluefold copies the job there, trains it with the tool you chose, and brings back what was trained. If the connection breaks, the training goes on, and Bluefold picks it up again.

Cards from before the RTX 30 and A10, such as the T4, V100 and RTX 20, train in float16, and the run says so. They need more memory for the same model, and only TRL jobs do this. Jobs of LlamaFactory, ms-swift and Unsloth stop there before the first step and tell you.

We rent out no graphics cards and send you to nobody.

## Tools

Bluefold runs TRL, LlamaFactory, ms-swift, and MLX-LM in separate environments with pinned packages. For Axolotl and Unsloth, export a job to run on an NVIDIA computer. After training, merge the adapter into a model for local use or [serve it to evaluation tools](docs/api.md#the-address-for-other-tools).

The table covers all platforms combined. Available actions depend on your operating system and hardware. See **Tools** or run `bluefold tools show NAME` for details.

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
- **`~/.bluefold`** holds the research library with its PDFs and posts, your agent preference, what each agent last reported about its models and your plan, the count of Bluefold’s requests, the tools, the models you downloaded, and the key for other programs on this computer. Set `BLUEFOLD_HOME` to put it elsewhere.
- **The interface** connects to a service on this computer only. The desktop app requests a free local port. The browser interface started by the CLI defaults to port 4680. Each new service generates a fresh session key.

Uninstall the desktop app with your operating system, or use `uv tool uninstall bluefold` for a CLI installation. Keep your projects and `~/.bluefold` if you plan to use them again. See [where the desktop app stores files](docs/desktop.md#local-files).

## Long-term vision

**An AI agent that helps you build better AI.**

Our goal is for Bluefold to use the failure cases and decisions in your project to suggest the next experiment and help you verify it against your evaluation set.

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
