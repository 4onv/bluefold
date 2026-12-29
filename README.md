<h1 align="center">
  <a href="https://bluefold-ai.github.io/bluefold/"><img src="site/icon.svg" width="44" alt="" valign="middle"></a> Bluefold
</h1>

<p align="center">An open-source agent to fine-tune models, optimize inference, and build better agents.</p>

<p align="center">
  <strong><a href="https://bluefold-ai.github.io/bluefold/#download">Download Bluefold</a></strong>
  &nbsp;·&nbsp; <a href="https://bluefold-ai.github.io/bluefold/labs/">Try a demo</a>
  &nbsp;·&nbsp; <a href="docs/desktop.md">Docs</a>
</p>

[![Bluefold compares two inference endpoints. The faster one misses a refund the baseline handled correctly.](site/assets/inference.png)](https://bluefold-ai.github.io/bluefold/#inference)

<p align="center"><sub>Simulated benchmark · The faster endpoint handled 144 requests per second but missed one of eight refunds.</sub></p>

## Did the change help?

Run both versions on the same tasks. See which answers changed, how long they took, and what they cost.

| Workspace | Try it in your browser | Use your own data |
| --- | --- | --- |
| **Inference** | [Can three votes match five with 40% fewer tokens?](https://bluefold-ai.github.io/bluefold/paper/?k=3) | [Benchmark two endpoints](docs/workflows.md#optimize-inference) |
| **Post-training** | [Do the test prompts reuse training templates?](https://bluefold-ai.github.io/bluefold/labs/template-overlap/) | [Fine-tune a model](docs/workflows.md#try-fine-tuning) |
| **Agent evaluation** | [Did the fix still help under a two-second deadline?](https://bluefold-ai.github.io/bluefold/#example) | [Connect a Python agent](docs/connect.md) |

Run experiments manually or with [Codex, Claude Code, or a local model](docs/reference.md#your-agent-your-own-sign-in).

## Download Bluefold 0.2.4

Install desktop 0.2.3 below, then open **Settings → Updates** to get 0.2.4.

| Platform | Installer |
| --- | --- |
| macOS | [Apple silicon](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/Bluefold-0.2.3-mac-arm64.dmg) · [Intel](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/Bluefold-0.2.3-mac-x64.dmg) |
| Windows x64 | [Installer](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/Bluefold-0.2.3-win-x64.exe) |
| Linux x64 | [AppImage](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/Bluefold-0.2.3-linux-x64.AppImage) · [Debian / Ubuntu](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/Bluefold-0.2.3-linux-x64.deb) |

[Desktop setup](docs/desktop.md) · [In-app updates](docs/desktop.md#updating-bluefold) · [Python wheel](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.4/bluefold-0.2.4-py3-none-any.whl) · [Installer checksums](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/SHA256SUMS) · [Release notes](https://github.com/bluefold-ai/bluefold/releases/tag/v0.2.4)

The macOS app has an ad hoc signature and lacks notarization. The Windows installer is unsigned. See [installation and update instructions](docs/desktop.md#updating-bluefold) or use the [CLI](#command-line).

<details>
<summary>Training, updates, and older installations</summary>

Local training on macOS requires Apple silicon. On Windows, use [WSL 2](docs/desktop.md#train-with-wsl-2) for training and agent calls.

Open **Settings → Updates** and choose **Download**. Finish training and save your work before restarting. Legacy builds from the previous 0.2.0–0.6.0 series need [one manual install](docs/desktop.md#updating-bluefold).

</details>

<a name="turn-failures-into-tests"></a>

## Test your own agent

[Import saved responses](docs/eval.md#start-with-your-own-results) or choose **Home → Manual → Open sample project** to try eight refund cases offline. [Run the same checks in CI](examples/regression-ci/).

<details>
<summary>Explore the desktop app</summary>

[Trace a tool call](site/assets/connect.png) · [Inspect training](site/assets/training.png) · [Read a paper](site/assets/research.png)

[Evaluate](site/assets/score.png) → [Diagnose](site/assets/diagnose.png) → [Improve](site/assets/improve.png) → [Verify](site/assets/verify.png)

</details>

## Command line

Install with [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git.

```sh
uv tool install git+https://github.com/bluefold-ai/bluefold.git@v0.2.4
bluefold
```

[CLI guide](docs/reference.md#command-line) · [Python API](docs/api.md) · [Remote GPUs](docs/reference.md#a-graphics-card-of-your-own)

## Guides

<a name="optimize-inference"></a>
<a name="try-fine-tuning"></a>
<a name="from-paper-to-experiment"></a>
<a name="your-agent-your-own-sign-in"></a>
<a name="choose-a-model-and-check-your-usage"></a>
<a name="without-internet"></a>
<a name="a-graphics-card-of-your-own"></a>
<a name="tested-and-not-tested"></a>

- [Workflows](docs/workflows.md) · [From paper to experiment](docs/workflows.md#from-paper-to-experiment) · [Account usage](docs/reference.md#choose-a-model-and-check-your-usage)
- [Tools](docs/tools.md) · [Integrations](docs/lab-tools.md) · [Offline setup and privacy](docs/reference.md#without-internet) · [Tested configurations](docs/reference.md#tested-and-not-tested)

## Community

[Contribute](CONTRIBUTING.md) · [Open experiments](docs/workflows.md#community) · [Roadmap](ROADMAP.md) · [Report a bug](https://github.com/bluefold-ai/bluefold/issues/new?template=bug.yml) · [Security](SECURITY.md)

[Apache 2.0](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
