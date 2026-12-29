<h1 align="center">
  <a href="https://bluefold-ai.github.io/bluefold/"><img src="site/icon.svg" alt="" width="56" valign="middle"></a> Bluefold
</h1>

<p align="center">
  <a href="https://github.com/bluefold-ai/bluefold/releases/latest"><img src="https://img.shields.io/github/v/release/bluefold-ai/bluefold?label=release&amp;color=3576b8" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache_2.0-3576b8" alt="Apache 2.0 license"></a>
  <a href="docs/desktop.md"><img src="https://img.shields.io/badge/macOS_%C2%B7_Windows_%C2%B7_Linux-334760" alt="macOS, Windows and Linux"></a>
</p>

<h2 align="center">Build better agents and models.</h2>

<p align="center">An open-source agent to fine-tune models, optimize inference, and build better agents.</p>

<h3 align="center">
  <a href="https://bluefold-ai.github.io/bluefold/#download">Download Bluefold</a>
  &nbsp;·&nbsp; <a href="https://bluefold-ai.github.io/bluefold/#example">Try the demo →</a>
</h3>

[![Compare two versions of a simulated refund agent. The score rises from six to seven out of eight, but RF-012 regresses.](docs/pictures/compare-versions.png)](https://bluefold-ai.github.io/bluefold/#example)

## Did the change help?

Run the same tasks before and after a change. Work manually or with [your own Codex, Claude Code, or local model](docs/reference.md#your-agent-your-own-sign-in).

<table>
<tr>
<td width="48%" valign="middle">

### Evaluate agents

The new version fixed two answers and broke one. Set a two-second deadline to see why the gain disappears.

[Try the comparison](https://bluefold-ai.github.io/bluefold/#example) · [Connect your agent](docs/connect.md)

</td>
<td width="52%">
  <a href="https://bluefold-ai.github.io/bluefold/#connect"><img src="site/assets/dark/connect.png" width="100%" alt="Bluefold traces two receipt lookups, including the first failed call."></a>
</td>
</tr>
<tr>
<td valign="middle">

### Fine-tune models

Training loss keeps falling, but validation loss climbs after step 60. Compare checkpoints and check the test set for overlap.

[Check for overlap](https://bluefold-ai.github.io/bluefold/labs/template-overlap/) · [Train a model](docs/workflows.md#try-fine-tuning)

</td>
<td>
  <a href="https://bluefold-ai.github.io/bluefold/#train"><img src="site/assets/dark/training.png" width="100%" alt="Training and validation loss diverge in a simulated LoRA run."></a>
</td>
</tr>
<tr>
<td valign="middle">

### Optimize inference

The faster endpoint misses the same refund at every load. Compare output quality alongside latency, throughput, and cost.

[Try fewer tokens](https://bluefold-ai.github.io/bluefold/paper/?k=3) · [Benchmark endpoints](docs/workflows.md#optimize-inference)

</td>
<td>
  <a href="https://bluefold-ai.github.io/bluefold/#inference"><img src="site/assets/dark/inference.png" width="100%" alt="A simulated benchmark compares two endpoints at three concurrency levels."></a>
</td>
</tr>
<tr>
<td valign="middle">

### Test a research idea

Would fewer retries cut costs without losing successful tasks? Check the source passages and turn a finding into an experiment.

[Replay a study](https://bluefold-ai.github.io/bluefold/paper/) · [Research guide](docs/research.md#deep-research)

</td>
<td>
  <a href="https://bluefold-ai.github.io/bluefold/#research"><img src="site/assets/dark/research.png" width="100%" alt="A retry policy study with highlighted evidence from two example sources."></a>
</td>
</tr>
</table>

## Download Bluefold 0.2.3

| Platform | Installer |
| --- | --- |
| macOS | [Apple silicon](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/Bluefold-0.2.3-mac-arm64.dmg) · [Intel](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/Bluefold-0.2.3-mac-x64.dmg) |
| Windows x64 | [Installer](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/Bluefold-0.2.3-win-x64.exe) |
| Linux x64 | [AppImage](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/Bluefold-0.2.3-linux-x64.AppImage) · [Debian / Ubuntu](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/Bluefold-0.2.3-linux-x64.deb) |

[Desktop setup](docs/desktop.md) · [In-app updates](docs/desktop.md#updating-bluefold) · [Python wheel](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/bluefold-0.2.3-py3-none-any.whl) · [Installer checksums](https://github.com/bluefold-ai/bluefold/releases/download/v0.2.3/SHA256SUMS) · [Release notes](https://github.com/bluefold-ai/bluefold/releases/tag/v0.2.3)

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

[Trace a tool call](site/assets/dark/connect.png) · [Inspect training](site/assets/dark/training.png) · [Benchmark inference](site/assets/dark/inference.png) · [Read a paper](site/assets/dark/research.png)

[Evaluate](site/assets/score.png) → [Diagnose](site/assets/diagnose.png) → [Improve](site/assets/improve.png) → [Verify](site/assets/verify.png)

</details>

## Command line

Install with [uv](https://docs.astral.sh/uv/getting-started/installation/) and Git.

```sh
uv tool install git+https://github.com/bluefold-ai/bluefold.git@v0.2.3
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
