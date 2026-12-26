"""Checks with the real tools and real models: TRL on the Mac's graphics chip, and models that think first.

python checks/chip_and_thinking.py --model-dir FOLDER --big FOLDER [--data FOLDER --system TEXT] [name ...]
names: seeds big bigmlx ask small dpo bigdpo full limit old

--model-dir is SmolLM2 135M. --big is a model of the Qwen3 family with the thinking switch; it is only read.
--data holds train, practice and test.jsonl (default: the sample). One training run at a time; each check takes up to two minutes.
`old` needs --old, a project made with an engine before 0.6 whose run-0001 has finished and answered its practice questions.
"""

import argparse
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

import quiet

from bluefold.engine import api, device, models, thinking, tools

SAMPLE = Path(api.__file__).parent / "samples"
SYSTEM = "Reply with one word, the team for this message: BILLING, SHIPPING, ACCOUNT, PRODUCT or SALES."


def done(task, state="done"):
    while (task := api.task(task["id"], 5))["state"] in ("waiting", "running"):
        pass
    assert task["state"] == state, task
    return task["result"] if state == "done" else task


def new(name, folder=None, data=None, method="sft", steps=60, **options):
    data = data or a.data
    test = data / "test.jsonl" if method == "sft" else None
    settings = dict(maxSteps=steps, learningRate=0.001 if method == "sft" else 0.0005, maxNewTokens=8)
    return f"{WORK}/{name}", api.create_run(f"{WORK}/{name}", data / "train.jsonl", data / "practice.jsonl", test, method=method, model_dir=folder or a.model_dir,
                                            system=a.system, settings={**settings, **options.pop("settings", {})}, **options)


def train(project, run, state="finished"):
    api.close_model()
    quiet.wait(2)
    began = time.monotonic()
    api.start(project, run)
    while (row := api.run(project, run))["state"] not in ("finished", "failed", "stopped"):
        time.sleep(0.3)
    assert row["state"] == state, row
    return row, time.monotonic() - began


def clean(project, run, part="practice", base=False):
    """The number of right answers. No answer may hold a mark of thinking."""
    result = done(api.answer(project, run, part, base))
    rows = api.answers(project, run, part, base)
    assert not any(thinking.contains(r["response"]) or r["thinking"] for r in rows), rows
    return result["matches"]


def same_template(folder):
    folder = Path(folder)
    assert (folder / "out/chat_template.jinja").read_bytes() == (folder / "chat_template.jinja").read_bytes()


def seeds():
    """The small model on the chip, three start values, practice and test, and the template as the model has it."""
    said = []
    for seed in (42, 1, 2):
        project, made = new(f"seed-{seed}", settings=dict(seed=seed))
        assert made["device"] == "metal" and made["thinking"] is None and made["notes"] == [], made
        assert (Path(made["folder"]) / "chat_template.jinja").read_text() == models.template(a.model_dir)
        row, took = train(project, made["run"])
        practice = clean(project, made["run"])
        api.release(project, made["run"])
        said.append(f"{seed}: {practice} and {clean(project, made['run'], 'test')} of {row['rows']['test']}, {took:.0f} s")
    same_template(made["folder"])
    return "; ".join(said)


def big(tool="trl", **options):
    """The larger model without giving a template."""
    project, made = new(f"big-{tool}-{len(options)}", a.big, steps=120, tool=tool, **options)
    assert made["thinking"] == "off" and made["notes"] == [thinking.NOTE], made
    row, took = train(project, made["run"])
    assert row["thinkingNote"] == thinking.NOTE and row["thinking"] == "off" and row["device"] == "metal", row
    same_template(made["folder"])
    after, before = clean(project, made["run"]), clean(project, made["run"], base=True)
    config = (Path(made["folder"]) / "config.yaml").read_text()
    said = done(api.ask("Pedido TK-6443: ¿qué mostrador?", project=project, run=made["run"]))
    return f"{after} of {row['rows']['practice']} after, {before} before, {took:.0f} s, {'float32' if 'float32' in config else 'bfloat16'}; asked: {said['device']}, {said['answers'][0]['response']}"


def bigmlx():
    return big("mlx-lm")


def small():
    """The larger model in the way for models that are larger still: bfloat16 with checkpointing."""
    tried, device.TRIED = device.TRIED, 1
    try:
        project, made = new("saving", a.big, steps=120)
    finally:
        device.TRIED = tried
    config = (Path(made["folder"]) / "config.yaml").read_text()
    assert "dtype: bfloat16" in config and "activation_checkpointing: true" in config and "\nbf16: false" in config and "use_cpu: false" in config, config
    row, took = train(project, made["run"])
    said = done(api.ask("Pedido TK-6443: ¿qué mostrador?", project=project, run=made["run"]))
    return f"{clean(project, made['run'])} of {row['rows']['practice']}, {took:.0f} s; asked: {said['answers'][0]['response']}"


def ask():
    """The larger model without a run, in both tools: without thinking, with it, cut off while thinking, and its tokens."""
    found, said = api.add_model(a.big), []
    base = dict(model=found["name"], revision=found["revision"])
    question = "What is 17 plus 25? Reply with the number."
    for tool in ("trl", "mlx-lm"):
        for options in (dict(max_new_tokens=30), dict(max_new_tokens=700, thinking=True), dict(max_new_tokens=20, thinking=True)):
            result = done(api.ask(question, tool=tool, **base, **options))
            r = result["answers"][0]
            assert result["device"] == "metal" and not thinking.contains(r["response"]), result
            assert bool(r["thinking"]) == ("thinking" in options), r
            if options["max_new_tokens"] == 20:
                assert r["response"] == "" and r["capped"], r
            said.append(f"{tool} {r['response'][:40]!r} ({r['tokens']} tokens, {len(r['thinking'] or '')} letters of thinking)")
    off, on = (done(api.count_tokens([question], thinking=t, **base))["longest"] for t in (False, True))
    assert off == on + 4, (off, on)  # <think>, two line ends, </think>, two line ends
    return "; ".join(said) + f"; {off} and {on} tokens in the question"


def pairs(data):
    """Preference pairs: the right answer, and another answer from the same file."""
    folder = Path(WORK) / "pairs"
    folder.mkdir(exist_ok=True)
    for part in ("train", "practice"):
        rows = [json.loads(x) for x in (data / f"{part}.jsonl").read_text().splitlines()]
        names = sorted({r["response"] for r in rows})
        for r in rows:
            r["chosen"] = r.pop("response")
            r["rejected"] = names[names.index(r["chosen"]) - 1]
        (folder / f"{part}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return folder


def dpo(folder=None):
    """Preference pairs on the chip."""
    project, made = new("dpo-big" if folder else "dpo", folder, pairs(a.data), "dpo", steps=30)
    assert made["device"] == "metal", made
    row, took = train(project, made["run"])
    assert abs(row["practiceLossBefore"] - 0.6931) < 0.02 and row["practiceLoss"] == "down", row
    same_template(made["folder"])
    named = json.loads((Path(made["folder"]) / "out/adapter_config.json").read_text())["base_model_name_or_path"]
    assert named == row["model"], named
    asked = api.answers(project, made["run"]) if clean(project, made["run"]) is not None else None
    space = subprocess.run(["du", "-sk", f"{made['folder']}/out"], capture_output=True, text=True).stdout.split()[0]
    return f"practice loss {row['practiceLossBefore']:.3f} to {row['practiceLossAfter']:.3f}, {took:.0f} s, {len(asked)} answers without marks, out/ takes {int(space) / 1024:.0f} MB, trained model names {named}"


def bigdpo():
    return dpo(a.big)


def full():
    """The chip runs out of memory. TRL gets a share of the memory that is far too small, through a wrapper around its command."""
    home, real = Path(WORK) / "home", tools.find("trl")
    env = home / "tools" / real.name
    (env / "bin").mkdir(parents=True)
    (env / "installed.json").write_text((real / "installed.json").read_text())
    for name in ("trl", "python"):
        # https://docs.pytorch.org/docs/2.16/mps_environment_variables.html
        (env / "bin" / name).write_text(f'#!/bin/bash\nexport PYTORCH_MPS_HIGH_WATERMARK_RATIO=0.04 PYTORCH_MPS_LOW_WATERMARK_RATIO=0.02\nexec "{real}/bin/{name}" "$@"\n')
        (env / "bin" / name).chmod(0o755)
    before, os.environ["BLUEFOLD_HOME"] = os.environ["BLUEFOLD_HOME"], str(home)
    try:
        project, made = new("full")
        row, _ = train(project, made["run"], "failed")
        assert row["endedBy"] == "out_of_memory", row
        found = api.add_model(a.big)
        end = done(api.ask("Hello", model=found["name"], revision=found["revision"], tool="trl"), "failed")
        assert end["code"] == "out_of_memory", end
        return f"{row['reason']} | asking: {end['reason']}"
    finally:
        api.close_model()
        os.environ["BLUEFOLD_HOME"] = before


def limit():
    """Quick steps on the chip: the time left has to be right half way, and the warning has to come well before the limit."""
    project, made = new("limit", steps=1500, settings=dict(timeLimitMinutes=1))
    api.close_model()
    quiet.wait(2)
    api.start(project, made["run"])
    warned, told = None, []
    while (row := api.run(project, made["run"]))["state"] in ("waiting", "running"):
        if row["secondsLeft"] is not None:
            told.append((time.monotonic(), row["step"], row["secondsLeft"]))
        if row["warnings"] and not warned:
            warned = (row["step"], row["warnings"][0])
        time.sleep(0.5)
    assert row["endedBy"] == "time_limit" and warned and warned[0] < row["step"] / 2, (row, warned)
    # Against the pace of the second half, which was not known yet when the guess was made.
    (t1, s1, left), (t2, s2, _) = told[len(told) // 2], told[-1]
    really = (1500 - s1) * (t2 - t1) / (s2 - s1)
    assert really / 2 < left < really * 2, (left, really)
    return f"at step {warned[0]}: {warned[1]} Half way it said {left} s, at the pace that followed {really:.0f} s. {row['reason']} at step {row['step']}"


def old():
    """A run made with an older engine keeps answering on the processor, with the same answers."""
    said = {r["id"]: r["response"] for r in api.answers(a.old, "run-0001")}
    assert clean(a.old, "run-0001") is not None
    assert {r["id"]: r["response"] for r in api.answers(a.old, "run-0001")} == said
    row = api.run(a.old, "run-0001")
    questions = [dict(id=r["id"], prompt=r["question"]) for r in api.answers(a.old, "run-0001")]
    result = done(api.ask(questions, project=a.old, run="run-0001"))
    assert result["device"] == "cpu" == row["device"] and {r["id"]: r["response"] for r in result["answers"]} == said, result
    base = done(api.ask(questions[:3], project=a.old, run="run-0001", base=True))
    api.release(a.old, "run-0001") if not row["testQuestions"] else None
    return f"{len(said)} answers as before, on {result['device']}, base too ({base['device']}); test {done(api.answer(a.old, 'run-0001', 'test'))['matches']}"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--big", type=Path)
    p.add_argument("--data", type=Path, default=SAMPLE)
    p.add_argument("--system", default=SYSTEM)
    p.add_argument("--old", type=Path)
    p.add_argument("names", nargs="*")
    a = p.parse_args()
    a.model_dir, bad = a.model_dir.absolute(), 0
    WORK = tempfile.mkdtemp(prefix="chip_and_thinking-", dir=os.environ.get("BLUEFOLD_CHECKS"))
    print("Project:", WORK, "engine", api.version(), "from", Path(api.__file__).parent, flush=True)
    for name in a.names or ("seeds", "big", "bigmlx", "ask", "small", "dpo", "bigdpo", "full", "limit", "old"):
        began = time.monotonic()
        try:
            text = "passed  " + globals()[name]()
        except (AssertionError, api.Problem) as e:
            text, bad = f"FAILED  {str(e)[:1500]} {getattr(e, 'detail', '') or ''}", bad + 1
        print(f"{name:8} {time.monotonic() - began:4.0f} s  {text}", flush=True)
    api.close_model()
    raise SystemExit(bool(bad))
