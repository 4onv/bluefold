# Bluefold

**One local app for agent evaluation and model post-training.**

Follow an agent’s tool calls, investigate failures and compare versions in **Eval**. Move reviewed examples into **Train**, fine-tune a model with LoRA and test its answers on separate cases.

[Find and study papers](docs/research.md) · [Try the Eval workflow](docs/eval.md) · [Measure agent performance](examples/agent-eval/README.md) · [Follow a live trace](docs/trace-watch.md) · [Python API](docs/api.md#agent-eval)

Use the toolbar to switch between Codex, Claude Code and other agents you’ve connected. In **Research**, find a paper, ask your agent for a practical experiment and save the paper and your notes for offline study.

## Download Bluefold 0.4.1

Install this version once to get **Bluefold → Check for Updates…**. Compatible updates download just the interface and Python service. Select **Automatically Check for Updates** for optional daily notifications.

| Platform | Installer |
| --- | --- |
| macOS | [Apple silicon](https://github.com/bluefold-ai/bluefold/releases/download/v0.4.1/Bluefold-0.4.1-mac-arm64.dmg) · [Intel](https://github.com/bluefold-ai/bluefold/releases/download/v0.4.1/Bluefold-0.4.1-mac-x64.dmg) |
| Windows x64 | [Installer](https://github.com/bluefold-ai/bluefold/releases/download/v0.4.1/Bluefold-0.4.1-win-x64.exe) |
| Linux x64 | [AppImage](https://github.com/bluefold-ai/bluefold/releases/download/v0.4.1/Bluefold-0.4.1-linux-x64.AppImage) · [Debian / Ubuntu](https://github.com/bluefold-ai/bluefold/releases/download/v0.4.1/Bluefold-0.4.1-linux-x64.deb) |

[Desktop setup](docs/desktop.md) · [In-app updates](docs/desktop.md#updating-bluefold) · [Python wheel](https://github.com/bluefold-ai/bluefold/releases/download/v0.4.1/bluefold-0.4.1-py3-none-any.whl) · [SHA256SUMS](https://github.com/bluefold-ai/bluefold/releases/download/v0.4.1/SHA256SUMS) · [Release notes](https://github.com/bluefold-ai/bluefold/releases/tag/v0.4.1)

Each installer includes Python and uv. Bluefold downloads training tools and models when you request them. The macOS app has an ad hoc signature and no Apple notarization. The Windows installer is unsigned. If your system blocks the app, keep its protections in place and use the [command line](#command-line) where permitted.

**Windows** supports local trace analysis, paper search and reading, data preparation, comparisons, live logs and saved runs. For agent calls and training, use [WSL 2](docs/desktop.md#windows). Local training on macOS requires Apple silicon.

[Get started](#start) · [Supported tools](#tools) · [Python API](docs/api.md) · [Testing and limitations](#tested-and-not-tested) · [Contributing](CONTRIBUTING.md)

![The agent switcher in a sample Eval trace with example connections](docs/pictures/switch-agent.png)

Bluefold runs on your computer. It requires no Bluefold account and sends no telemetry. Once your tools and models are installed, you can [work offline](#without-internet). If you choose a cloud agent, [review what it receives](#your-agent-your-own-sign-in).

## What it does

- **Evaluates agents** from Codex, Claude Code and OTLP JSON traces. Check a single local log as it changes, review selected steps with your own agent, and track fixed and regressed cases across versions.
- **Measures reliability and efficiency.** Compare the same cases across versions, check repeatability and inspect cost per pass, token use and latency where measurements are available.
- **Builds a local research library.** Search recent papers or paste an arXiv ID. Save abstracts, reading guides, private notes and available article text across projects.
- **Trains** with TRL, LlamaFactory, ms-swift or MLX-LM, on a Mac, on a computer with an NVIDIA card, or on one you reach with SSH. For Axolotl and Unsloth it writes jobs that a computer with an NVIDIA card trains. Every tool gets an environment of its own with fixed versions, and all of them are asked and compared in the same way.
- **Improves with your own agent.** Claude Code, Codex, Cursor, Antigravity or Gemini CLI looks at the numbers and says which settings to try next and why. Bluefold checks the proposal, trains it, asks the practice questions and shows the agent the result. A model in Ollama, LM Studio or llama.cpp can do the same without internet, and so can a fixed plan without any AI.
- **Checks honestly.** Your examples are split into training rows, practice questions and test questions. The test questions work once, for one run. The answer is better, worse or uncertain, and uncertain is said when it could be luck.
- **Compares** two result files of lm-eval, Inspect, promptfoo, EvalScope, DeepEval or NeMo Gym, question by question.
- **Watches** the logs of any other trainer, such as verl, OpenRLHF or NeMo RL, and of runs you start yourself, also while they train.
- **Hands over.** One whole model for Ollama, vLLM, SGLang, llama.cpp, LM Studio or MLX-LM, an address where evaluation tools can question it, and its curves for TensorBoard, Trackio, Aim, SwanLab or Weights & Biases.

You can also use Bluefold from the command line and [Python](docs/api.md).

## Start

To try Eval without a model or an agent account, open **Eval → Monitor** and choose **Open sample project**. Inspect the two failed tool calls in RF-018 from version 1.7, then open **Regression** to compare versions.

For your own files, choose **New project** from the project menu. **Compare** reads two sets of evaluation results. **Watch** follows a training log as it changes, even without a project.

On Apple silicon, Linux or [WSL 2](docs/desktop.md#windows), choose **Train on the sample** in an empty project. Bluefold installs a training tool and downloads a small model (272 MB) to sort fictional messages to a shop. On an M4 Pro, MLX-LM and the model took about 0.8 GB in total and training took about 40 seconds.

All sample messages follow the same 20 patterns. In one trial the model got all 40 test questions right, but only 13 of 20 reworded messages. Use the sample to learn the workflow.

### Command line

For a separate terminal installation, use [uv](https://docs.astral.sh/uv/getting-started/installation/) with the [release wheel](https://github.com/bluefold-ai/bluefold/releases/download/v0.4.1/bluefold-0.4.1-py3-none-any.whl) or install the tagged source with Git as shown below. The desktop app does not require this step.

```sh
uv tool install git+https://github.com/bluefold-ai/bluefold.git@v0.4.1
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

Sign in through the agent’s own program. Open **Agent** in the toolbar and choose the program or model server you want to use. Open the same menu under its new name to switch agents or choose **No agent** to clear the preference. Bluefold saves the agent ID and optional model name locally. The choice applies to future requests. Running jobs keep their original settings.

**Train → Improve** starts with **Fixed plan**. Choose **Use agent** to have the selected agent propose the next run. In **Research**, choose **Use agent** to ask for keywords or a [reading guide](docs/research.md).

For [trace review](docs/eval.md#ask-your-own-agent), preview the structural event summary first. Only the selected reviewer gets the approved message, together with static review instructions and a response schema. It sees the recorded outcome and step metadata. Case names, labels and raw logs stay out. Sign-in and model discovery may contact your configured providers.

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
| Any other program or OpenAI-compatible server | a line in `~/.bluefold/agents.json` | | no |

```sh
bluefold agents                        # which ones are here, and who pays
bluefold agents test claude
bluefold improve run-0001 --agent claude --goal "It mixes up billing and account questions"
```

[Training loss chart](docs/pictures/run.png) · [Fixed-plan results](docs/pictures/improve.png) from an earlier desktop build.

In this example, the offline fixed plan trained for a second epoch. The practice score rose from 29/40 to 40/40. The held-out test questions were untouched.

Bluefold starts the program you installed, exactly as its maker ships it, and that program uses the sign-in you made there. The agent switcher does not ask for or store a password or access token. The questions count towards your own plan, and the terms of that plan apply. For a team or a service that runs without you, use an API key.

**For training plans, the agent gets** the settings, the losses, how many answers were right, how the runs ended, the names of the tool and the base model, and the goal you typed. Practice questions with their answers and your system prompt only when you allow a number of them. Test questions never. When a tool fails, the agent learns what kind of error it was, and the words of the error stay with you, because they can hold a path or a piece of a row. The window shows the first message before anything is sent, and the exact text of every message is kept in your project.

**Agent access.** Bluefold starts each CLI session in an empty folder and disables tools where the program allows. On macOS it also tries to block access to your project. Use only programs you trust. For training, the agent proposes numbers within fixed limits and Bluefold starts the runs. You set how many runs and how many minutes at most.

## Without internet

Training, planning with the fixed plan or a model on your computer, the last check, comparing, watching and the window all work without internet. These are the only times when Bluefold goes online:

| When | Where to | What is sent |
| --- | --- | --- |
| You check for desktop updates or enable daily checks | GitHub | A request for the latest stable release and its signed manifest. Selecting **Update** requests the appropriate file. |
| You install a tool | PyPI, and GitHub if a matching Python is missing | the names of the packages |
| You download a model | Hugging Face, or the address in `HF_ENDPOINT` | the model's name, and the Hugging Face login of this computer if there is one |
| You start an agent that runs in the cloud | its maker, through its own program | the training summary, approved trace review or the research question and selected public paper metadata described in [Research](docs/research.md) |
| You search or look up a paper | arXiv, with Hugging Face Papers as a fallback | the search keywords or arXiv ID |
| You download article text or follow an original paper link | arXiv | the arXiv ID, through Bluefold for text or your browser for a link |
| You open agent discovery | your programs and configured model servers | sign-in and model availability requests |
| You train on a computer of your own | that computer, with SSH | the run's folder with your training and practice rows, and the test questions for the last check. That computer then gets the tool and the model itself |

The training and evaluation tools that Bluefold starts are told to stay offline and to report nothing home. Commands for services such as Weights & Biases are only shown. Nothing happens until you run them yourself.

For a computer that never has internet, make a kit on one of the same kind that does:

```sh
bluefold pack /Volumes/USB/bluefold-kit --tool mlx-lm --model HuggingFaceTB/SmolLM2-135M-Instruct
```

Then copy the folder over and run `sh install.sh` in it. It needs no internet, no Python and no uv there. A drive formatted as FAT32 cannot hold files over 4 GB. exFAT can. ms-swift cannot go into a kit, because some of its packages exist only as source code. Once installed, it works without internet like the others.

## A graphics card of your own

```sh
bluefold computers add mybox me@192.168.1.20
bluefold new --train train.jsonl --practice practice.jsonl --test test.jsonl --model NAME --on mybox
bluefold run run-0001 --on mybox
```

That computer is a Mac, or runs Linux and has an NVIDIA card. It needs uv, and an SSH key that works without a password. Bluefold copies the job there, trains it with the tool you chose, and brings back what was trained. If the connection breaks, the training goes on, and Bluefold picks it up again.

Cards from before the RTX 30 and A10, such as the T4, V100 and RTX 20, train in float16, and the run says so. They need more memory for the same model, and only TRL jobs do this. Jobs of LlamaFactory, ms-swift and Unsloth stop there before the first step and tell you.

We rent out no graphics cards and send you to nobody.

## Tools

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

Methods today, all with LoRA: SFT with every training tool, and DPO with TRL, LlamaFactory and ms-swift. GRPO and other kinds of training with rewards are planned.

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
- **`~/.bluefold`** holds the research library, your agent preference, the tools, the models you downloaded, and the key for other programs on this computer. Set `BLUEFOLD_HOME` to put it elsewhere.
- **The interface** connects to a service on this computer only. The desktop app requests a free local port. The browser interface started by the CLI defaults to port 4680. Each new service generates a fresh session key.

Uninstall the desktop app with your operating system, or use `uv tool uninstall bluefold` for a CLI installation. Keep your projects and `~/.bluefold` if you plan to use them again. See [where the desktop app stores files](docs/desktop.md#local-files).

## Work on it

See [CONTRIBUTING.md](CONTRIBUTING.md). All calls are described in [docs/api.md](docs/api.md), and the reasons behind the design in [docs/design.md](docs/design.md).

## Licence

[Apache License 2.0](LICENSE). The window contains work of others, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The tools and models that Bluefold installs come from their makers and keep their own licences.

The names of the tools and agents belong to their owners. Bluefold is not made or endorsed by any of them.
