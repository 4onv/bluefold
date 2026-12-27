# Bluefold community roadmap

Help AI engineers and researchers turn a question into an experiment someone else can repeat. [Propose an experiment](https://github.com/bluefold-ai/bluefold/issues/new?template=experiment.yml) or pick an [open task](https://github.com/bluefold-ai/bluefold/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22).

## Now

We’re looking for three independent reviews of the [three-run refund demo](https://bluefold-ai.github.io/bluefold/#stability). Compare **Retry once** with **Return unknown** in your browser, then [tell us what you would test next](https://github.com/bluefold-ai/bluefold/issues/1). One sentence is enough.

| Question | Next step | How to verify it |
| --- | --- | --- |
| [Does the excerpt match the cited paper?](https://github.com/bluefold-ai/bluefold/issues/6) | Give the [reading guide validator](tests/test_paper_agent.py) two synthetic abstracts. | Preserve the order of valid recommendations and reject an excerpt taken from the other paper. |
| Can a saved paper guide a test? | [Save a public paper](docs/research.md) and attach it to [a change plan](docs/eval.md#plan-and-verify-a-change). | Reopen the plan. Check that the paper ID and title match and that private notes stay in the library. |
| [Can a perfect first run hide a late second one?](https://github.com/bluefold-ai/bluefold/issues/5) | Keep both answers correct and change only the second duration in the [report tests](tests/test_decision_report.py). | With a 100 ms deadline, check the results for 100 ms, 101 ms, and missing timing evidence. |
| [Does an answer at the deadline count?](https://github.com/bluefold-ai/bluefold/issues/2) | Check the [version comparison](https://bluefold-ai.github.io/bluefold/#example) against the desktop scorecard just before and at 2,750 ms. | [Test both scores](tests/test_site.py). The two versions should go from 4/8 each to 6/8 and 7/8 at the boundary. |
| [Can we see an earlier failure after a successful retry?](https://github.com/bluefold-ai/bluefold/issues/3) | Add a synthetic Claude Code stream to the [trace reader tests](tests/test_trace_readers.py). | Check that both attempts remain visible, the final runtime succeeds and private content stays out of the result. |
| [What else can a passing answer hide?](https://github.com/bluefold-ai/bluefold/issues/new?template=case.yml) | Propose a [small example](examples/agent-eval/README.md) where the text matches but a separate check fails or lacks evidence. | Another contributor can reproduce the result offline and explain which check changed the decision. |

## Next

These are ideas for contributors to test and discuss.

- **Reproducible experiments.** Pick a public paper and propose a small comparison using public or synthetic inputs. Name the baseline, the one variable to change, and a metric that could disprove the hypothesis. Include enough detail for another contributor to repeat the comparison.
- **Trace imports.** Compare imports from Codex, Claude Code or OpenTelemetry with the [supported formats](docs/eval.md#bring-a-real-trace). Report any missing or misclassified steps. For a new reader, include a minimal, sanitized export from the actual tool and a test that checks what the reader retains.
- **[Hardware verification](https://github.com/bluefold-ai/bluefold/issues/new?template=compatibility.yml).** Try a sample run started by Bluefold on Linux with an NVIDIA GPU or [inside WSL 2](docs/desktop.md#train-with-wsl-2). Record the versions, hardware and result, including any failed step. Use confirmed runs to update the [tested configurations](README.md#tested-and-not-tested).

## Help choose what comes next

Add evidence to an [open request](https://github.com/bluefold-ai/bluefold/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22help%20wanted%22) or [propose a task](https://github.com/bluefold-ai/bluefold/issues/new?template=proposal.md). Describe who runs into the problem, how to reproduce it safely and what a fix should change. Keep private data out of reports. The [contribution guide](CONTRIBUTING.md) covers setup, reviews and how to help maintain an area.
