# From paper to experiment

[Try the browser demo](https://bluefold-ai.github.io/bluefold/paper/) · [Watch the walkthrough](https://bluefold-ai.github.io/bluefold/paper/walkthrough.mp4) · [Inspect the questions](questions.json)

## Can five answers beat one?

In [Self-Consistency Improves Chain of Thought Reasoning in Language Models](https://arxiv.org/abs/2203.11171v4), Wang et al. (ICLR 2023, Section 2) sample several solutions and aggregate the final answers. We adapted that idea to a small model and 16 original arithmetic questions.

**Our prediction** was that five sampled answers would yield more exact matches than one greedy answer while keeping every previously correct answer. We counted the input and output tokens for both methods.

| Method | Exact matches | Fixed | Regressed | Total tokens |
| --- | ---: | ---: | ---: | ---: |
| Greedy | 3/16 | — | — | 3,499 |
| Vote of 3 | 8/16 | 5 | 0 | 10,273 |
| **Vote of 5** | **8/16** | **5** | **0** | **17,220** |
| Vote of 7 | 9/16 | 6 | 0 | 24,167 |

**Why did the score improve?** On [Q02](https://bluefold-ai.github.io/bluefold/paper/?k=5&q=Q02), the theater seats 9 × 15 − 7 = 128 people. Greedy gave 72. Two samples gave 128, one gave 72 and two could not be parsed. In the four other fixes the greedy output itself did not parse. Exact match here measures both arithmetic and format compliance. We cannot tell how many of the unparsed outputs contained correct arithmetic.

Three votes achieved the same score as five on this run, saving 6,947 tokens. On [Q07](https://bluefold-ai.github.io/bluefold/paper/?k=7&q=Q07), moving from five samples to seven broke a tie and fixed one more answer. These exploratory comparisons share samples. One small study cannot establish a general effect or replicate the paper’s benchmark scores.

## Open the comparison in Bluefold

Clone the repository, then run these commands from its root in a Python 3.11+ virtual environment. Once Bluefold is installed, the default replay works offline and needs no model.

```sh
python -m pip install -e .
python examples/paper-to-experiment/replay.py ./paper-demo
```

1. In [Bluefold](https://bluefold-ai.github.io/bluefold/#download), choose **Home → Open folder…** and open the new `paper-demo` folder. The web client started with `bluefold open` works too.
2. Select **Verify change** under **Planned change**. You can also open **Monitor → Q01 · greedy · fail → Verify change**. The change plan cites the paper. Four correct answers (25%) would beat the baseline of three. The candidate clears this goal with no regressions.
3. In **Regression**, compare `greedy` with `vote-5`. Check **Evidence and usage** for total tokens. **Review report** still blocks release. Eight failures remain and runtime status is unknown.
4. Change the sample count with `--k 3` or `--k 7`. Choose a new output folder for every replay. The script refuses to replace an existing folder.

For a linked citation in the desktop app, add `--save-paper`. This optional step looks up arXiv 2203.11171v4 online and saves the record to your Bluefold library. Open **Research → Library** to read it. The default replay includes the reference as text and leaves your library alone.

```sh
python examples/paper-to-experiment/replay.py ./linked-demo --save-paper
```

[replay.py](replay.py) reconstructs a single model span per greedy answer, labels it with the reference integer, saves the change plan and scores the vote as an answer-only candidate through the [Bluefold API](../../docs/api.md#agent-eval). The spans carry the observed token counts. Runtime status, prices and elapsed times remain unknown.

## Collect new answers

[record.py](record.py) runs a local chat model. Install the optional Python binding in a compatible environment and supply a GGUF model you already have. A run makes 128 calls. Use `--gpu-layers 0` for CPU inference or `--questions PATH` for another file in the same format.

```sh
python -m pip install llama-cpp-python==0.3.16
python examples/paper-to-experiment/record.py /path/to/model.gguf fresh.json
python examples/paper-to-experiment/replay.py ./fresh-demo --recording fresh.json
```

To use the browser data directly, choose **Get data** and pass the downloaded JSON to `--recording`. **Save report** exports the selected comparison as Markdown.

### Recording protocol

- We used Qwen2.5 1.5B Instruct, Q4_K_M, llama-cpp-python 0.3.16 on Apple silicon. The [recording](../../site/paper/recording.js) includes the model file digest, prompt, worked example, sampling settings, seed rule, parsed answers and token counts. It omits completion text. New draws can vary across runtimes and hardware.
- One greedy completion at temperature 0 and seven sampled completions at 0.7 use the same question and worked example. Each completion has a 256-token limit. The reference answer stays out of the prompt.
- We score the first five samples for the main test. The first three and all seven give two additional views of the same recording. The greedy completion never votes.
- The parser requires a trailing integer labeled `Answer:`. It ignores letter case and bold markers and accepts a final period. A missing answer abstains but still costs tokens. The most frequent integer wins, including when just one answer parses. The earliest tied answer wins a tie. A vote with no parsed answers fails.

**Next experiment.** Would the gain survive a requirement for two matching answers? Keep the cases and draws fixed, then report abstentions, fixes and regressions. [Propose your experiment](https://github.com/bluefold-ai/bluefold/issues/new?template=experiment.yml).
