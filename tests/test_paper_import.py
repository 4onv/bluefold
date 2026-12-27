"""Validate the browser's local recording import and its Markdown export."""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="Browser import runs in JavaScript")
def test_paper_recording_import():
    script = r"""
        const assert = require("node:assert/strict")
        global.window = {}
        require("./site/paper/recording.js")
        require("./site/paper/experiment.js")
        const { readRecording, score, report } = window.bluefoldExperiment
        const example = window.bluefoldRecording
        const data = JSON.parse(JSON.stringify(example))
        delete data.sha256
        data.model = "lab/model_8B:1"
        data.runtime = "OpenAI-compatible chat completions"
        data.key = data.cases[0].samples[0].private = "DO_NOT_EXPORT"
        const parsed = readRecording(JSON.stringify(data))
        assert.equal(parsed.model, data.model)
        assert.ok(!JSON.stringify(parsed).includes("DO_NOT_EXPORT"))
        for (const k of [3, 5, 7]) {
            assert.deepEqual(score(parsed, k), score(example, k))
            const saved = report(parsed, score(parsed, k))
            assert.ok(saved.includes(data.model))
            assert.ok(saved.includes("Vote of " + k))
            assert.doesNotMatch(saved, /DO_NOT_EXPORT|Q4_K_M|GGUF|Replay this comparison|undefined/)
        }
        assert.match(report(example, score(example, 5)), /Replay this comparison/)

        for (const text of ["null", "[]", "not JSON", "window.bluefoldRecording = {}"]) {
            assert.throws(() => readRecording(text))
        }
        for (const change of [
            record => record.model = "bad`\n![link](https://example.org/)",
            record => record.model = "<img>",
            record => record.cases.reverse(),
            record => record.cases.pop(),
            record => record.cases[1].id = "Q01",
            record => record.cases[1].question = "changed",
            record => record.cases[1].expected++,
            record => record.cases[1].samples.pop(),
            record => record.cases[1].greedy = null,
            record => record.cases[1].greedy.answer = false,
            record => record.cases[1].samples[1].answer = 2 ** 53,
            record => record.cases[1].samples[1].input = -1,
            record => record.cases[1].samples[1].output = 1.5,
            record => record.cases[1].samples[1].output = Number.MAX_SAFE_INTEGER,
        ]) {
            const changed = JSON.parse(JSON.stringify(data))
            change(changed)
            assert.throws(() => readRecording(JSON.stringify(changed)))
        }
        for (const row of data.cases) {
            row.greedy = { answer: row.expected, input: 0, output: 0 }
            row.samples = [0, row.expected, null, row.expected, 0, null, null].map(
                answer => ({ answer, input: 0, output: 0 })
            )
        }
        const result = score(readRecording(JSON.stringify(data)), 5)
        assert.equal(result.before.totalTokens, 0)
        assert.equal(result.after.pass, 0)
        assert.equal(result.regressed, 16)
        assert.equal(result.rows[0].answer, 0)
        assert.equal(result.met, false)
    """
    root = Path(__file__).resolve().parents[1]
    subprocess.run(["node", "-e", script], cwd=root, check=True, timeout=10)
