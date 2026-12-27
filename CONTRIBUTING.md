# Working on Bluefold

Help AI engineers and researchers check an idea, reproduce an experiment, or catch a regression. [Propose an experiment](https://github.com/bluefold-ai/bluefold/issues/new?template=experiment.yml) using a public paper and a measurable result.

Your first contribution can be one sentence. [Open the refund demo in your browser](https://bluefold-ai.github.io/bluefold/#stability), look at the second run under **Retry once** and switch to **Return unknown**. [What would you test next?](https://github.com/bluefold-ai/bluefold/issues/1) The demo uses simulated data and needs no installation.

[Good first issues](https://github.com/bluefold-ai/bluefold/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22) · [Help wanted](https://github.com/bluefold-ai/bluefold/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22help%20wanted%22) · [Roadmap](ROADMAP.md) · [Development setup](#set-up)

## Pick a first contribution

- **[Check a citation](https://github.com/bluefold-ai/bluefold/issues/6).** Use two invented abstracts to show that an excerpt belongs to its cited paper. The test runs locally with Python.
- **Check a research workflow.** Follow [the research guide](docs/research.md) with a public arXiv ID. Confirm that you can save the paper, reopen its abstract offline, and [attach its citation to a plan](docs/eval.md#plan-and-verify-a-change). Report the first step that failed. For a code contribution, see the [paper library tests](tests/test_paper_library.py).
- **[Share a case](https://github.com/bluefold-ai/bluefold/issues/new?template=case.yml).** Give one invented input and the result you expect. For example, if the first lookup times out and the retry returns a valid receipt, the agent should report the receipt’s status. See the [sample results](examples/agent-eval/README.md).
- **Add a test.** Check that [a successful retry preserves the failed attempt](https://github.com/bluefold-ai/bluefold/issues/3) in the [trace reader tests](tests/test_trace_readers.py), or [test the exact deadline](https://github.com/bluefold-ai/bluefold/issues/2) in the [web and desktop comparison](tests/test_site.py). See the [trace reader](bluefold/trace_readers.py) and [supported formats](docs/eval.md#bring-a-real-trace).
- **[Check a training setup](https://github.com/bluefold-ai/bluefold/issues/new?template=compatibility.yml).** Pick a combination from [testing and limitations](README.md#tested-and-not-tested). Report the hardware, software versions, settings, and results on public or synthetic examples. A failed run is useful too.

Look for an [existing issue](https://github.com/bluefold-ai/bluefold/issues) to comment on or [open a new one](https://github.com/bluefold-ai/bluefold/issues/new/choose). Keep raw logs, account details, tokens, private prompts, local paths and customer data out of public reports. Use [private vulnerability reporting](#security-problems) for security issues.

## From a first pull request to reviewing changes

1. **Choose one task.** Check the issue for work in progress. Comment with the case you plan to cover. For a new integration or a scoring change, describe the expected behavior and a small example before writing the full patch.
2. **Open a draft pull request.** Fork the repository and work on a branch. Link the issue, show what happens before and after, and list the checks you ran. If you get stuck, share the smallest example and the question blocking you.
3. **Review another case.** Reproduce it independently. Leave a comment describing the result, the environment and anything you could not verify. Anyone can help with this.
4. **Offer to maintain an area.** If you keep coming back to the same examples, trace format or platform, propose a scope in an issue. Agree with the maintainers on which reports to triage, tests to look after and changes to review. Maintainers handle merges and releases.

When reviewing a change, explain which behavior you checked and how to reproduce it. Distinguish a required fix from a suggestion. Credit people who supplied examples or verified results, with their permission. See our [code of conduct](CODE_OF_CONDUCT.md).

## Set up

From the root of your fork, use [uv](https://docs.astral.sh/uv/) with Python 3.11 or newer. Use Node 22.12 or newer to build the window. The website demo test needs Node 22 or newer. These checks run without a GPU or an agent account.

```sh
uv venv
uv pip install -e ".[dev]"
.venv/bin/pytest -q tests/test_trace_readers.py
.venv/bin/pytest -q -rs tests/test_site.py    # the demo comparison skips if Node is missing
```

On Windows, use `.venv\Scripts\pytest.exe` and `.venv\Scripts\ruff.exe` for pytest and Ruff. For the full Python suite and style checks, run the following from the repository root.

```sh
.venv/bin/pytest -n 4          # about two minutes. No model, no network and no account is used
.venv/bin/ruff check .
```

The tests use stand-ins for the training tools and the agents. These use the real ones, and take longer:

```sh
.venv/bin/python checks/real.py --model-dir FOLDER --tool trl    # trains the sample: trl, llamafactory, ms-swift or mlx-lm
.venv/bin/python checks/offline.py KIT       # the whole way without network, on a Mac. The file says how to make the kit
.venv/bin/python checks/ssh.py               # a run over a real SSH connection, from this computer to itself
.venv/bin/python checks/serving.py PROJECT RUN    # one whole model in Ollama, llama.cpp and MLX-LM, with the printed commands
```

`checks/tools_and_models.py`, `changes_later.py`, `chip_and_thinking.py`, `passes.py`, `at_once.py` and `groups.py` try single parts of the engine with real models, such as limits, lost programs, several seeds and answers in groups. Each file says at the top what it needs.

## The window

`ui/` holds its source, `bluefold/web/` what is built from it. Both are in the repository, so that nobody needs Node to install Bluefold.

```sh
cd ui && npm ci
npm run build                  # writes ../bluefold/web
npm run notices                # after a change of packages: writes ../THIRD_PARTY_NOTICES.md
```

`bluefold open --no-browser` prints the address. The page is read from disk each time, so a build and a reload are enough. If you also use the published app, start it with `BLUEFOLD_HOME=~/.bluefold-dev bluefold open`. Otherwise a window that is already open with the same version is used again.

`ui/clicks.mjs` uses the built window with clicks only and the real tools, from a new project to one whole model. It takes a few minutes and finds what the tests cannot see. It says at the top what it needs.

Run these checks in `ui/` with the same Playwright setup. They use isolated projects and simulated providers.

| Command | Coverage |
| --- | --- |
| `node home.mjs` | Sample project, saved plan, paired verification and narrow Home layout |
| `node cycle.mjs` | Suite goals, scoring limits, saved decisions and follow-up diagnosis |
| `node assistant.mjs` | Agent consent, editable proposals, prompt trials and research handoff |
| `node eval.mjs` | Trace redaction, regression scoring, DPO handoff, and responsive layouts |
| `node switch-agent.mjs` | Agent, model and effort selection across Eval, Train, and Research, plan usage, saved preferences, and consent |
| `node research.mjs` | Research search, review, and reading workflows |
| `node windows.mjs` | Windows navigation with a simulated platform response |

## Desktop builds

The [desktop workflow](.github/workflows/desktop.yml) builds each package on its target operating system. Use Python 3.12, uv, Node 24 and an empty `desktop/runtime` directory. On Windows, first copy the Linux archive described below into `desktop/`.

```sh
python desktop/runtime.py desktop/runtime
cd desktop
npm ci
npm test
npm run build
python smoke.py
```

This builds **Bluefold Dev**, a separate app that can be installed and open next to the published one.

| | Bluefold | Bluefold Dev |
| --- | --- | --- |
| Command | `npm run build:release` | `npm run build`, or `npx electron .` from the source |
| Application ID | `org.bluefold.desktop` | `org.bluefold.desktop.dev` |
| Window profile and lock | `bluefold-desktop` | `bluefold-desktop-dev` |
| Data folder | `~/.bluefold` | `~/.bluefold-dev` |
| Updates | From the published releases | None. Build it again |

Both use `~/Bluefold` for new projects. Each app queues only its own training, so avoid training in both at once. `BLUEFOLD_HOME` still chooses another data folder for either app.

Only the release workflow needs `build:release`. To test that package here, run `python smoke.py --release`, then delete `desktop/out`. A copy left there has the published app's ID, and the system may open it instead of the installed app.

`smoke.py` opens a hidden window with an isolated profile. It checks the renderer, the local API and shutdown. Run it under `xvfb-run -a` on a headless Linux builder. On Windows it tests the unpacked app locally. The disposable GitHub runner installs the EXE first.

To prepare the WSL component, run the following commands from the repository root on Linux x86-64, after building the runtime from the same revision.

```sh
tar -czf desktop/linux-runtime.tar.gz -C desktop/runtime .
python desktop/test_wsl.py desktop/linux-runtime.tar.gz
```

This exercises extraction and startup using simulated WSL kernel and path information. A Windows host with a working WSL 2 distribution is needed to verify actual forwarding and training.

## Where things are

| | |
| --- | --- |
| `bluefold/engine/` | Runs, records, answers and comparisons. It knows nothing of agents or other computers |
| `bluefold/trainers.py`, `templates/`, `locks/` | The training tools next to those of the engine: their settings, their steps and their packages. Start here to add one |
| `bluefold/api.py` | Every call. The window and the command line use nothing else |
| `bluefold/agents.py`, `plan.py`, `improve.py`, `verdict.py` | Who plans, how, and the last check |
| `bluefold/choices.py`, `spent.py` | The models and plan limits an agent reports, and the count of our own requests |
| `bluefold/computers.py`, `there.py` | Training on another computer. `there.py` runs on that one, with nothing but Python |
| `bluefold/traces.py`, `trace_readers.py`, `trace_review.py`, `trace_watch.py` | Agent Eval, local collection, labels, regression suites and the handoff to Train |
| `bluefold/logs.py`, `evals.py`, `convert.py` | Reading what other tools write: logs, results, examples |
| `bluefold/merge.py`, `endpoint.py` | Handing a finished run to other tools |
| `bluefold/kit.py` | The folder for a computer without internet |
| `bluefold/catalog.py` | What Bluefold does with each tool, and what was tried |

## Security problems

Use [private vulnerability reporting](SECURITY.md) for security problems. Leave sensitive details out of public issues and pull requests.

## Rules

- **Say what was tried.** `tested` in `catalog.py` and `agents.py` names a version, and only when the real program was on the other side. Everything else is called "not tested".
- **No surprise on the network.** A new address, or anything new that leaves the computer, has to be started by the person, and stands in the table in the README.
- **Test questions stay back.** Nothing may read, show or send them before they are used.
- **A reader brings a real file.** Put a small file that the tool itself wrote into `tests/files`, without names, addresses and paths of a person.
- **Plain words.** Errors and texts say what happened and what to do next, in one or two short sentences.

By sending a change you agree that it is published under the Apache License 2.0.
