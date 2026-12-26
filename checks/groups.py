"""Answers in groups with a real model and the real run.sh, where padding could go wrong. Trains nothing.

python checks/groups.py RUN ENV [edges] [memory]     RUN: a finished TRL run. ENV: the folder of the installed TRL. HF_HUB_CACHE: where its model is

edges    short next to long, a group of one, no system prompt, longer than the model can take, cut off next to finished, thinking
memory   the graphics chip really runs out of memory, the run is killed, and it goes on
Works on a copy in a temporary folder. The run itself is only read.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
RUN, ENV, names = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), sys.argv[3:] or ["edges", "memory"]
WORK = Path(tempfile.mkdtemp(prefix="bluefold-groups-"))


def write(path, rows):
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def job(name, questions, thinking=None, **limits):
    folder = WORK / name
    shutil.copytree(RUN, folder, ignore=shutil.ignore_patterns("answers", "cache", "hf-home", "trackio", "log.txt"))
    for file, target in (("answer.py", "answer.py"), ("engine_trl.py", "engine.py")):
        shutil.copy(HERE / "bluefold/engine/templates" / file, folder / target)
    (folder / "run.sh").write_text((HERE / "bluefold/engine/templates/run.sh").read_text().replace("@TRAIN@", "false"))
    spec = json.loads((folder / "job.json").read_text())
    spec["limits"].update(limits)
    spec["systemPrompt"] = ""  # a question brings its own, or none
    if thinking:
        spec["thinking"] = "on"
        text = (folder / "chat_template.jinja").read_text()
        (folder / "chat_template.jinja").write_text(re.sub(r"^\{%- set enable_thinking = false %\}\n", "", text))
    (folder / "job.json").write_text(json.dumps(spec))
    write(folder / "questions/practice.jsonl", questions)
    return folder


def run(folder, *more, **env):
    return subprocess.run(["bash", "run.sh", "answer", "practice", *more], cwd=folder, env={**os.environ, "BLUEFOLD_ENV": str(ENV), **env}, capture_output=True, text=True)


def read(folder, name="practice"):
    return {r["id"]: r for r in map(json.loads, (folder / f"answers/{name}.jsonl").read_text().splitlines())}


def bare(r):
    return {k: r[k] for k in ("response", "thinking", "tokens", "inputTokens", "capped", "finishReason")}


def q(id, text, system=None):
    return dict(id=id, messages=([dict(role="system", content=system)] if system else []) + [dict(role="user", content=text)])


def both(name, questions, base, **options):
    """One at a time, and in groups. Returns the groups' answers after comparing every field."""
    more = ["--base"] if base else []
    file = "practice-before" if base else "practice"
    found = []
    for size in (1, 32):
        folder = job(f"{name}-{size}", questions, answersAtOnce=size, **options)
        done = run(folder, *more)
        assert not done.returncode, done.stdout[-1500:]
        found.append(read(folder, file))
    alone, group = found
    other = [k for k in alone if bare(alone[k]) != bare(group[k])]
    print(f"  {name:28} {len(alone)} questions, tokens {min(r['inputTokens'] for r in group.values())} to {max(r['inputTokens'] for r in group.values())}, "
          f"groups of {sorted({r['meta']['group']['size'] for r in group.values()})}, cut off {sum(r['capped'] for r in group.values())}, different answers: {other or 'none'}", flush=True)
    return group, other


def edges():
    plain = ["Hi", "What is the capital of France?", "Name a colour.", "Is water wet? Answer yes or no."]
    long = "The box arrived late and one corner was wet. " * 60
    wrong = []
    for base in (False, True):
        side = "before" if base else "trained"
        _, other = both(f"short and long, {side}", [q("s", "Hi"), q("l", long + "What is wrong?")], base, maxNewTokens=24)
        wrong += other
        _, other = both(f"one question, {side}", [q("one", plain[1])], base, maxNewTokens=24)
        wrong += other
        _, other = both(f"no system prompt, {side}", [q(str(n), t) for n, t in enumerate(plain)] + [q("sys", plain[1], "Answer in one word.")], base, maxNewTokens=24)
        wrong += other
    group, other = both("cut off next to finished", [q("short", "Say only the word yes."), q("list", "Count from 1 to 100, separated by commas."), q("hi", "Hi")], True, maxNewTokens=40)
    assert {r["capped"] for r in group.values()} == {True, False}, {k: bare(r) for k, r in group.items()}
    wrong += other
    most = json.loads(next(Path(os.environ["HF_HUB_CACHE"]).glob(f"models--{json.loads((RUN / 'job.json').read_text())['base']['model'].replace('/', '--')}/snapshots/*/config.json")).read_text())["max_position_embeddings"]
    if most <= 10000:
        group, other = both("longer than the model takes", [q("huge", long * (most // 500) + "What is wrong?"), q("a", plain[1]), q("b", "Hi")], True, maxNewTokens=8)
        assert group["huge"]["inputTokens"] > most and group["huge"]["meta"]["group"]["size"] == 1
        wrong += other
    if json.loads((RUN / "job.json").read_text()).get("thinking") == "off":
        group, other = both("thinking", [q(str(n), t) for n, t in enumerate([*plain, "What is 17 plus 5?"])], True, thinking=True, maxNewTokens=220)
        assert any(r["thinking"] for r in group.values())
        print("   ", {k: (len(r["thinking"] or ""), r["response"][:40], r["capped"]) for k, r in group.items()})
        wrong += other
    print("Different from one at a time:", wrong or "nothing")


def memory():
    """PyTorch refuses memory above a share of what Metal recommends: https://github.com/pytorch/pytorch/blob/v2.16.0/docs/source/mps_environment_variables.rst"""
    text = "The box arrived late and one corner was wet. "
    questions = [q(str(n), text * (20 + n % 13) + f"What is wrong with order {n}?") for n in range(40)]
    share = os.environ.get("SHARE", "0.07")
    tight = dict(PYTORCH_MPS_HIGH_WATERMARK_RATIO=share, PYTORCH_MPS_LOW_WATERMARK_RATIO=share)
    folder = job("memory", questions, answersAtOnce=32, maxNewTokens=24)
    child = subprocess.Popen(["bash", "run.sh", "answer", "practice"], cwd=folder, env={**os.environ, "BLUEFOLD_ENV": str(ENV), **tight}, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    log = folder / "log.txt"
    while child.poll() is None and not (log.exists() and "answered" in log.read_text()):
        time.sleep(0.02)
    os.killpg(child.pid, signal.SIGKILL)
    child.wait()
    text = log.read_text()
    said = [x for x in text.splitlines() if "answered" in x or "at once" in x]
    kept = read(folder)
    print("  until killed:", said, f"{len(kept)} answers kept", flush=True)
    assert "Going on with" in text and 0 < len(kept) < 40, text[-1500:]
    done = run(folder, **tight)
    assert not done.returncode, done.stdout[-1500:]
    rows = read(folder)
    assert len(rows) == 40 and all(rows[k]["meta"]["date"] == r["meta"]["date"] for k, r in kept.items())
    whole = job("memory-whole", questions, answersAtOnce=32, maxNewTokens=24)
    (whole / "answers").mkdir()
    shutil.copy(folder / "answers/practice-groups.json", whole / "answers")
    assert not run(whole).returncode
    straight = read(whole)
    assert all(bare(rows[k]) == bare(straight[k]) and rows[k]["meta"]["group"] == straight[k]["meta"]["group"] for k in rows)
    print("  went on with groups of", sorted({r["meta"]["group"]["size"] for r in rows.values()}), "and gave the same 40 answers as a run that went through")


try:
    for name in names:
        print(name, flush=True)
        {"edges": edges, "memory": memory}[name]()
finally:
    shutil.rmtree(WORK)
