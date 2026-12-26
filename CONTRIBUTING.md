# Working on Bluefold

Help people see whether a change to their agent or model worked. You can start with the [eight simulated refund cases](examples/agent-eval/README.md) on a laptop, without a GPU or an agent account.

## Pick a first contribution

- **Check a score.** Try the two-second deadline in the [sample investigation](README.md#start). If a result looks wrong, [open an issue](https://github.com/bluefold-ai/bluefold/issues/new) with the Bluefold version, operating system, steps, and expected and observed scores.
- **Support a trace format.** Compare the [accepted trace formats](docs/eval.md#bring-a-real-trace) with a small, safe example from your tool. Include a test for a successful retry or a failed tool call. See [the trace reader](bluefold/trace_readers.py) and [its tests](tests/test_trace_readers.py).
- **Check a training setup.** Pick a combination from [testing and limitations](README.md#tested-and-not-tested). Report the hardware, software versions, settings, and results on public or synthetic examples. A failed run is useful too.

Remove account details, tokens, prompts, private paths, and customer data from public reports. Use [private vulnerability reporting](#security-problems) for security issues.

## Set up

You need [uv](https://docs.astral.sh/uv/), and Node 22 or newer if you change the window.

```sh
uv venv && uv pip install -e ".[dev]"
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

`bluefold open --no-browser` prints the address. The page is read from disk each time, so a build and a reload are enough.

`ui/clicks.mjs` uses the built window with clicks only and the real tools, from a new project to one whole model. It takes a few minutes and finds what the tests cannot see. It says at the top what it needs.

Run these checks in `ui/` with the same Playwright setup. They use isolated projects and simulated providers.

| Command | Coverage |
| --- | --- |
| `node cycle.mjs` | Suite goals, scoring limits, saved decisions and follow-up diagnosis |
| `node assistant.mjs` | Agent consent, editable proposals, prompt trials and research handoff |
| `node eval.mjs` | Trace redaction, regression scoring, DPO handoff, and responsive layouts |
| `node switch-agent.mjs` | Agent selection across Eval, Train, and Research, saved preferences, and consent |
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

The last command opens a hidden window with an isolated profile. It checks the renderer, the local API and shutdown. Run it under `xvfb-run -a` on a headless Linux builder. On Windows it tests the unpacked app locally. The disposable GitHub runner installs the EXE first.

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
| `bluefold/computers.py`, `there.py` | Training on another computer. `there.py` runs on that one, with nothing but Python |
| `bluefold/traces.py`, `trace_readers.py`, `trace_review.py`, `trace_watch.py` | Agent Eval, local collection, labels, regression suites and the handoff to Train |
| `bluefold/logs.py`, `evals.py`, `convert.py` | Reading what other tools write: logs, results, examples |
| `bluefold/merge.py`, `endpoint.py` | Handing a finished run to other tools |
| `bluefold/kit.py` | The folder for a computer without internet |
| `bluefold/catalog.py` | What Bluefold does with each tool, and what was tried |

## Security problems

Please do not write them into a public issue. Use "Report a vulnerability" on the repository's Security page, so that only the maintainers can read it.

## Rules

- **Say what was tried.** `tested` in `catalog.py` and `agents.py` names a version, and only when the real program was on the other side. Everything else is called "not tested".
- **No surprise on the network.** A new address, or anything new that leaves the computer, has to be started by the person, and stands in the table in the README.
- **Test questions stay back.** Nothing may read, show or send them before they are used.
- **A reader brings a real file.** Put a small file that the tool itself wrote into `tests/files`, without names, addresses and paths of a person.
- **Plain words.** Errors and texts say what happened and what to do next, in one or two short sentences.

By sending a change you agree that it is published under the Apache License 2.0.
