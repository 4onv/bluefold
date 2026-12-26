# Changes

## 0.6.0

- **Follow an experiment from trace to decision.** Open **Observe**, **Evaluate**, **Diagnose**, **Improve**, **Verify**, or **Repeat** in the sidebar. Training settings now live under **Train → Plan runs**.
- **Choose Manual or Agent on Home.** Work without an agent or ask your own agent to [analyze up to 100 recent execution traces](docs/eval.md#ask-your-own-agent) or find research. Review the request before sending and edit any proposal before saving.
- **Plan a measurable change.** Pick an experiment and a target for correctness, latency, cost, tokens, or reliability. Attach a saved paper from your local library. Training is optional. Reinforcement learning runs outside Bluefold.
- **[Test a prompt](docs/eval.md#test-a-prompt).** Preview the instruction and up to 12 task inputs. Bluefold scores the answers as a new version. Reference answers stay local. This test does not replay your deployed agent.
- **[Save a decision](docs/eval.md#record-a-decision).** Compare matched cases, record why you chose **Keep**, **Revise**, or **Revert**, and plan the next change from history.

On **0.4.1 or 0.5.0**, choose **Bluefold → Check for Updates… → Update**. On **0.4.0 or earlier**, [install the new version once](docs/desktop.md#updating-bluefold).

## 0.5.0

- **Start with a failure.** On a fresh Home screen, open the sample project directly at a failed refund lookup. In your own project, Home suggests a running job, a planned change, or a failed case to revisit.
- **Plan and verify a change.** Save one proposed improvement on a trace. Apply it in your own agent, then choose **Verify change** on a regression case to compare versions. The note stays local and separate from reviews, scores, and training exports. [Walkthrough](docs/eval.md#plan-and-verify-a-change) · [Python API](docs/api.md#agent-eval)
- **Try the [interactive demo](https://bluefold-ai.github.io/bluefold/#example)** to see how a deadline affects the refund agent’s score.

On **0.4.1**, choose **Bluefold → Check for Updates…**. On **0.4.0 or earlier**, [install the new version once](docs/desktop.md#updating-bluefold).

## 0.4.1

- **Check for Updates…** in the Bluefold menu shows the available version and download size. Choose **Update** to install or **Later** to keep working. Daily checks are optional.
- Compatible releases update the interface and Python service together with a small signed package. The desktop checks both before accepting the new version and can fall back after an interrupted restart.
- Native runtime changes use a verified installer. [Update instructions](docs/desktop.md#updating-bluefold) cover the one-time installation for 0.4.0 and earlier.

## 0.4.0

- **Switch agents from the toolbar.** Use your own Codex, Claude Code, other installed CLI or model server across Eval, Train and Research. The saved preference contains the agent ID and optional model name. Changes affect future requests. Improve still starts with the fixed plan.
- **Investigate an agent in Eval.** Import Codex, Claude Code or OTLP JSON traces, follow a live log, replay steps and ask an agent to investigate a previewed event summary.
- **Compare the same cases.** The agent scorecard reports fixes, regressions, missing evidence, latency and usage. Check repeated trials and apply deadlines or cost caps to recorded results.
- **Train from reviewed corrections.** Export selected examples to SFT or DPO, keep regression cases separate and compare the resulting model on held-out cases.
- **Read papers in Research.** Search recent submissions or import an arXiv ID. Ask an agent for an abstract-based guide with a supporting excerpt, proposed experiment and limitations. Save guides, notes and available article text locally.
- **Use a lighter desktop layout.** The Mac window combines native controls with a compact toolbar. Jump between workspaces from the keyboard.

Native Windows supports local Eval, paper search, offline reading and data preparation. Agent calls and training require [WSL 2](docs/desktop.md#train-with-wsl-2) on Windows.

## 0.3.0

- **Desktop apps** for macOS on Apple silicon and Intel, Windows x64 and Linux x64. Each app includes Python and uv. Training packages and models download on demand. The browser interface, CLI and Python API remain available.
- **Native Windows mode** lets you prepare SFT and DPO data, compare evaluation files, follow logs, save runs and browse the tools catalog.
- **WSL 2 mode** runs the Linux backend inside your default x86-64 WSL 2 distribution. Choose **Bluefold → Restart with WSL 2** to access the training workflow. This requires an existing distribution with localhost forwarding.
- **Platform-aware navigation** follows the operating system running the backend, including when a Windows desktop connects to Linux. Python clients can call `bluefold.api.platform()`.

See the [desktop guide](docs/desktop.md) for downloads, checksum verification, signing status and platform limits.

## 0.2.0

- **LlamaFactory and ms-swift train as well**, with SFT and DPO, on this computer or on one of your own with SSH. Bluefold installs them, follows them, asks what they trained and compares it, as it does with TRL. They get the tokens ready-made, so the model sees the same text in training and when it answers.
- **Jobs for Unsloth**, with SFT. A computer with an NVIDIA card trains them, as with Axolotl.
- DPO on a computer of your own no longer needs the base model on this one, if LlamaFactory or ms-swift trains there.
- A kit for a computer without internet can hold LlamaFactory. ms-swift cannot go into one, because some of its packages exist only as source code.

None of the three has been tried on an NVIDIA card yet. The [README](README.md#tested-and-not-tested) says what was tried.

## 0.1.1

- **Older NVIDIA cards.** With TRL, cards from before the RTX 30 and A10, such as the T4, V100 and RTX 20, train in float16. With 0.1.0 a run stopped there at its first step. Make such jobs again.
- **Answers in groups.** With TRL, 32 questions are answered together, and both sides are asked in the same groups. The setting `answersAtOnce` changes that. When memory runs out, it goes on with half as many.
- **How often a run goes through the rows** now follows from their number, so that it sees about 800 rows in all: 4 times with 220 rows, once with more than 3,000. With 0.1.0 it was always once, and preference pairs still are.
- The fixed plan first trains twice as long if the practice loss has not risen by the end.
- When a run fails, its reason comes from the training itself, and not from answers that were asked before or after it.

## 0.1.0

The first version.

- Trains with TRL (SFT, DPO) and MLX-LM (SFT) with LoRA, on this computer or on one of your own with SSH. Writes jobs for Axolotl.
- Plans the next runs with a fixed plan, with Claude Code, Codex, Cursor, Antigravity or Gemini CLI and your own sign-in, or with a model in Ollama, LM Studio or llama.cpp.
- Checks a run once with test questions that were kept back, and says better, worse or uncertain.
- Compares results of lm-eval, Inspect, promptfoo, EvalScope, DeepEval and NeMo Gym, question by question.
- Reads logs of TensorBoard, MLflow, Trackio and most trainers, also while they train.
- Makes one whole model for Ollama, vLLM, SGLang, llama.cpp, LM Studio and MLX-LM, and answers evaluation tools in OpenAI's format.
- Works without internet, and brings itself, tools and models to a computer that never had any.
