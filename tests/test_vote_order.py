"""Test the interactive order check separately from the original experiment."""

import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(not shutil.which("node"), reason="The order check runs in the browser")
def test_vote_order():
    script = """
        const assert = require("node:assert/strict")
        global.window = {}
        require("./recording.js")
        require("./experiment.js")
        const data = window.bluefoldRecording
        const { score, report, compareOrder } = window.bluefoldExperiment
        const original = JSON.stringify(data)
        for (const [k, pass, changed, flips] of [
            [3, 5, 4, ["Q08", "Q10", "Q15"]],
            [5, 10, 4, ["Q07", "Q12"]],
            [7, 8, 6, ["Q13"]],
        ]) {
            const study = score(data, k)
            const saved = report(data, study)
            const result = compareOrder(study)
            assert.equal(result.pass, pass)
            assert.equal(result.changes.length, changed)
            assert.deepEqual(result.changes.filter(c => c.flipped).map(c => study.rows[c.index].id), flips)
            assert.equal(report(data, study), saved)
            assert.equal(JSON.stringify(data), original)
        }

        // All unparsed, zero vs. zero, two incorrect winners, and a tie that
        // stays tied with the same winner because both ends contain zero.
        const samples = [[null, null, null], [0, 0, 1], [1, null, 2], [0, 1, 1, null, 0]]
        const cases = samples.map(values => ({
            expected: 0, greedy: data.cases[0].greedy,
            samples: values.map(answer => ({ answer, input: 0, output: 0 })),
        }))
        assert.deepEqual(compareOrder(score({ cases }, 5)), {
            pass: 2, changes: [{ index: 2, reversed: 2, flipped: false }],
        })
        assert.deepEqual(compareOrder(score({ cases: cases.slice(0, 2) }, 3)), { pass: 1, changes: [] })
    """
    root = Path(__file__).resolve().parents[1]
    subprocess.run(["node", "-e", script], cwd=root / "site/paper", check=True, timeout=10)
