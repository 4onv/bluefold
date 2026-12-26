# Bluefold

**A local workbench for post-training and evaluating language models.**

Run LoRA fine-tuning, compare answers side by side, and track training loss from a browser or the command line. Use your Mac or connect to your own GPU over SSH.

[Get started](#start) · [Supported tools](#tools) · [Python API](docs/api.md) · [Testing and limitations](#tested-and-not-tested) · [Contributing](CONTRIBUTING.md)

![Bluefold charts training and practice loss over 110 steps of an MLX-LM run](docs/pictures/run.png)

Bluefold runs on your computer. It requires no Bluefold account and sends no telemetry. Once your tools and models are installed, you can [work offline](#without-internet). If you choose a cloud agent, [review what it receives](#your-agent-your-own-sign-in).

## What it does

- **Trains** with TRL, LlamaFactory, ms-swift or MLX-LM, on a Mac, on a computer with an NVIDIA card, or on one you reach with SSH. For Axolotl and Unsloth it writes jobs that a computer with an NVIDIA card trains. Every tool gets an environment of its own with fixed versions, and all of them are asked and compared in the same way.
- **Improves with your own agent.** Claude Code, Codex, Cursor, Antigravity or Gemini CLI looks at the numbers and says which settings to try next and why. Bluefold checks the proposal, trains it, asks the practice questions and shows the agent the result. A model in Ollama, LM Studio or llama.cpp can do the same without internet, and so can a fixed plan without any AI.
- **Checks honestly.** Your examples are split into training rows, practice questions and test questions. The test questions work once, for one run. The answer is better, worse or uncertain, and uncertain is said when it could be luck.
- **Compares** two result files of lm-eval, Inspect, promptfoo, EvalScope, DeepEval or NeMo Gym, question by question.
- **Watches** the logs of any other trainer, such as verl, OpenRLHF or NeMo RL, and of runs you start yourself, also while they train.
- **Hands over.** One whole model for Ollama, vLLM, SGLang, llama.cpp, LM Studio or MLX-LM, an address where evaluation tools can question it, and its curves for TensorBoard, Trackio, Aim, SwanLab or Weights & Biases.

Everything in the window can also be done with commands and from [Python](docs/api.md).

## Start

You need macOS on Apple silicon or Linux, and [uv](https://docs.astral.sh/uv/getting-started/installation/).

```sh
uv tool install git+https://github.com/bluefold-ai/bluefold.git@v0.2.0
bluefold
```

The window opens in your browser. "Train on the sample" installs a training tool, downloads a very small model (272 MB) and trains it to sort made-up messages to a shop. With MLX-LM on a Mac that needs about 0.8 GB in all, and the training itself took 40 seconds on an M4 Pro.

The sample shows how everything works. Its model is of no use beyond that: all the messages follow the same 20 patterns, so it can get 40 of 40 test questions right, but of 20 messages in other words it sorted only 13 right when we tried.

The same in a terminal:

```sh
bluefold sample --start                # the first run
bluefold improve run-0001 --runs 3     # up to three more, planned by the fixed plan
bluefold verdict RUN --yes             # is the best one really better? Uses the test questions, once
```

With your own examples in one file (OpenAI messages, ShareGPT, Alpaca, CSV, Label Studio, Argilla and others):

```sh
bluefold split examples.jsonl          # makes the three files and prints the next command
```

Every command after it prints the next one, too, up to the last check.

## Your agent, your own sign-in

| Agent | You need | Sign in with | Tested by us |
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

![The offline fixed plan doubled training from 55 to 110 steps. The practice score rose from 29/40 to 40/40.](docs/pictures/improve.png)

In this example, the offline fixed plan trained for a second epoch. The practice score rose from 29/40 to 40/40. The held-out test questions were untouched.

Bluefold starts the program you installed, exactly as its maker ships it, and that program uses the sign-in you made there. Bluefold never reads, stores or passes on a login. The questions count towards your own plan, and the terms of that plan apply. For a team or a service that runs without you, use an API key.

**What an agent gets:** the settings, the losses, how many answers were right, how the runs ended, the names of the tool and the base model, and the goal you typed. Practice questions with their answers and your system prompt only when you allow a number of them. Test questions never. When a tool fails, the agent learns what kind of error it was, and the words of the error stay with you, because they can hold a path or a piece of a row. The window shows the first message before anything is sent, and the exact text of every message is kept in your project.

**What an agent can do:** answer. It works in an empty folder, its own tools are switched off as far as its program allows, and on a Mac the system also keeps it out of your project. It proposes numbers within fixed limits, and Bluefold starts the runs. You set how many runs and how many minutes at most.

## Without internet

Training, planning with the fixed plan or a model on your computer, the last check, comparing, watching and the window all work without internet. These are the only times when Bluefold goes online:

| When | Where to | What is sent |
| --- | --- | --- |
| You install a tool | PyPI, and GitHub if a matching Python is missing | the names of the packages |
| You download a model | Hugging Face, or the address in `HF_ENDPOINT` | the model's name, and the Hugging Face login of this computer if there is one |
| You start an agent that runs in the cloud | its maker, through its own program | what is listed above |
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

What Bluefold does with each tool. `bluefold tools show NAME` says more, and the Tools page of the window has the same.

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

Which one? On a Mac, MLX-LM takes the least space and is the quickest to install. TRL is the one we know best, also on NVIDIA cards. Choose LlamaFactory or ms-swift if you work with it already. With the same rows and settings, both ended close to TRL in our tests: almost the same loss, and at most two of 40 answers apart.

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
- Windows is not supported.

If something here does not work for you, please open an issue. The output of the command with `--json` helps, and it holds no examples of yours unless you asked for them.

## Where things are

- **Your project** is a normal folder. `history.jsonl` holds what happened and is only ever added to, `runs/` has a folder for each run, `improve/` every message to an agent, `models/` the whole models you made.
- **`~/.bluefold`** holds the tools, the models you downloaded, and the key for other programs on this computer. Set `BLUEFOLD_HOME` to put it elsewhere.
- **The window** is served to this computer only, on port 4680, with a new key each time.

To remove everything: `uv tool uninstall bluefold`, and delete `~/.bluefold`. Your projects stay.

## Work on it

See [CONTRIBUTING.md](CONTRIBUTING.md). All calls are described in [docs/api.md](docs/api.md), and the reasons behind the design in [docs/design.md](docs/design.md).

## Licence

[Apache License 2.0](LICENSE). The window contains work of others, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The tools and models that Bluefold installs come from their makers and keep their own licences.

The names of the tools and agents belong to their owners. Bluefold is not made or endorsed by any of them.
