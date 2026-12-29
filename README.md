# Bluefold

**Build better agents and models. Run them more efficiently.**

Bluefold is an open-source AI agent that helps you optimize inference, fine-tune models, and catch regressions. Compare answers, latency, and cost on your own tasks.

**[Try Bluefold Labs](https://bluefold-ai.github.io/bluefold/labs/)** · **[Download Bluefold](https://bluefold-ai.github.io/bluefold/#download)**

[![In one Qwen2.5 1.5B recording, voting on three samples used 10,273 tokens instead of 17,220 for five. Both solved the same 8 of 16 math problems.](docs/pictures/qwen-votes.svg)](https://bluefold-ai.github.io/bluefold/paper/?k=3&q=Q08#order)

**Would you switch to three samples?** [Reverse the sample order](https://bluefold-ai.github.io/bluefold/paper/?k=3&q=Q08#order). The first tied answer wins, so three samples now score **5/16** and five score **10/16**.

## Try it in your browser

No account, installation, or GPU needed.

- **[Inference optimization](https://bluefold-ai.github.io/bluefold/paper/?k=7&q=Q07).** Can seven samples solve a problem that five missed? [Replay locally](examples/paper-to-experiment/).
- **[Model post-training](https://bluefold-ai.github.io/bluefold/labs/template-overlap/).** No test message repeats a training prompt in this synthetic dataset. Hide the product names and all 40 match a training template. [Audit your data](examples/template-overlap/#audit-your-own-data).
- **[Agent evaluation](https://bluefold-ai.github.io/bluefold/#example).** A simulated refund agent improves from 6/8 to 7/8. With a two-second deadline, both versions score 4/8.

## Download Bluefold 0.2.2

Install desktop 0.2.1 below, then open **Settings → Updates** and choose **Download**. Save your work, finish local training and choose **Restart to update** to apply the 0.2.2 patch.

| Platform | Installer |
| --- | --- |
| macOS | [Apple silicon](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.1/Bluefold-0.2.1-mac-arm64.dmg) · [Intel](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.1/Bluefold-0.2.1-mac-x64.dmg) |
| Windows x64 | [Installer](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.1/Bluefold-0.2.1-win-x64.exe) |
| Linux x64 | [AppImage](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.1/Bluefold-0.2.1-linux-x64.AppImage) · [Debian / Ubuntu](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.1/Bluefold-0.2.1-linux-x64.deb) |

[Desktop setup](docs/desktop.md) · [In-app updates](docs/desktop.md#updating-bluefold) · [Python wheel](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.2/bluefold-0.2.2-py3-none-any.whl) · [Installer checksums](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.1/SHA256SUMS) · [Release notes](https://github.com/bluefold-ai/bluefold/releases/tag/v0.2.2)

On earlier versions, use **Check for Updates** to install desktop 0.2.1 first. Legacy 0.2.0–0.6.0 builds need [one manual install](docs/desktop.md#updating-bluefold).

The Mac app is ad hoc signed without notarization. The Windows installer is unsigned. If blocked, keep system protections enabled and use the [CLI](#command-line) where permitted.

Local training requires Apple silicon on macOS. On Windows, use [WSL 2](docs/desktop.md#train-with-wsl-2) for training and agent calls.

<a name="turn-failures-into-tests"></a>

## Test your own agent

Choose **Home → Manual → Open sample project** to inspect the refund failure offline. For your own tasks, [import saved responses](docs/eval.md#start-with-your-own-results) or [connect a Python agent](docs/connect.md). [Catch regressions in CI](examples/regression-ci/).

<details>
<summary>See the desktop app and a simulated inference benchmark</summary>

At four concurrent requests, the faster endpoint failed a refund case. Bluefold recommended the slower one because it still passed all eight.

[![Bluefold compares throughput and failed requests in a simulated inference benchmark](site/assets/inference.png)](docs/desktop.md#find-a-serving-configuration)

[Inspect training](site/assets/training.png) · [Connect an agent](site/assets/connect.png) · [Research a paper](site/assets/research.png)

[Evaluate](site/assets/score.png) → [Diagnose](site/assets/diagnose.png) → [Improve](site/assets/improve.png) → [Verify](site/assets/verify.png)

</details>

## Command line

For the standalone CLI, install with [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git.

```sh
uv tool install git+https://github.com/bluefold-ai/bluefold.git@v0.2.2
bluefold
```

[Train from the terminal](docs/reference.md#command-line) · [Python API](docs/api.md)

## Guides

<a name="optimize-inference"></a>
<a name="try-fine-tuning"></a>
<a name="from-paper-to-experiment"></a>
<a name="your-agent-your-own-sign-in"></a>
<a name="choose-a-model-and-check-your-usage"></a>

- **[Your agent, your own sign-in](docs/reference.md#your-agent-your-own-sign-in).** Use Codex, Claude Code, or a local model. [Check usage](docs/reference.md#choose-a-model-and-check-your-usage).
- **[Desktop tools in this branch](docs/tools.md)** — Inspect GPU profiles, compare training metrics, check remote jobs and verify code changes. See [optional integrations](docs/lab-tools.md).
- **[Walkthroughs](docs/workflows.md).** [Benchmark endpoints](docs/workflows.md#optimize-inference), [fine-tune a model](docs/workflows.md#try-fine-tuning), or [turn a paper into an experiment](docs/workflows.md#from-paper-to-experiment).

<a name="without-internet"></a>
<a name="a-graphics-card-of-your-own"></a>
<a name="tested-and-not-tested"></a>

[Offline setup and privacy](docs/reference.md#without-internet) · [Remote GPUs](docs/reference.md#a-graphics-card-of-your-own) · [Tested configurations](docs/reference.md#tested-and-not-tested)

## Community

[Contribute](CONTRIBUTING.md) · [Open experiments](docs/workflows.md#community) · [Roadmap](ROADMAP.md) · [Report a bug](https://github.com/bluefold-ai/bluefold/issues/new?template=bug.yml) · [Security](SECURITY.md)

[Apache 2.0](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
