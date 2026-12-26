# Changes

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
