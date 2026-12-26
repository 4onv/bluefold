"""TRL on the graphics chip, and models that think before they answer. Real models are in checks/chip_and_thinking.py."""

import importlib.util
import json
import platform
import shutil
import struct
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from bluefold.engine import (
    Problem,
    answers,
    api,
    ask,
    device,
    judge,
    models,
    tasks,
    thinking,
    tools,
)

from .conftest import REVISION

QWEN = """{%- for m in messages %}{{ '<|im_start|>' + m.role + '\\n' + ('<think>\\n\\n</think>\\n\\n' if m.role == 'assistant' and loop.last else '') + m.content + '<|im_end|>\\n' }}{%- endfor %}
{%- if add_generation_prompt %}{{ '<|im_start|>assistant\\n' }}{%- if enable_thinking is defined and enable_thinking is false %}{{ '<think>\\n\\n</think>\\n\\n' }}{%- endif %}{%- endif %}"""
ASK = [{"role": "user", "content": "a"}]


def model(place, template, **config):
    folder = place / "models--some--model/snapshots" / REVISION
    (folder / "tokenizer_config.json").write_text(json.dumps({"chat_template": template, "bos_token": {"content": "<s>"}, **config}))
    return folder


def make(place, folder, method="sft", **options):
    files = [place / f"{p}.jsonl" for p in ("train", "practice")]
    made = api.create_run("p", *files, method=method, model_dir=folder, **options)
    home = Path(made["folder"])
    return made, home, json.loads((home / "job.json").read_text()), yaml.safe_load((home / "config.yaml").read_text())


def test_the_switch_is_found_by_its_effect():
    render = thinking.renderer({})
    made, state = thinking.settle(QWEN, {}, False)
    assert state == "off" and made == "{%- set enable_thinking = false %}\n" + QWEN
    off = render(QWEN, ASK, enable_thinking=False)
    assert off.endswith("</think>\n\n") and {render(made, ASK, **k) for k in ({}, dict(enable_thinking=True), dict(enable_thinking=False))} == {off}
    assert thinking.settle(QWEN, {}, True) == (QWEN, "on")
    for plain in ("{{ messages }}", "{# enable_thinking #}{{ messages }}", "{% set enable_thinking = true %}{{ enable_thinking }}", "{{ strftime_now('%H:%M:%S.%f') }}",
                  "{{ raise_exception('no') if enable_thinking else 'x' }}", "{% broken"):
        assert thinking.settle(plain, {}, False) == (plain, None)
    # Off by default: "on" has to be written down, because MLX-LM passes true and TRL passes nothing.
    usually_off = "{{ 'deep' if thinking else 'quick' }}"
    assert thinking.settle(usually_off, {}, True) == ("{%- set thinking = true %}\n" + usually_off, "on")
    both = "{%- if thinking is defined %}{%- set t = thinking %}{%- else %}{%- set t = enable_thinking %}{%- endif %}{{ 'deep' if t else 'quick' }}"
    made, state = thinking.settle(both, {}, False)
    assert state == "off" and {render(made, ASK, **k) for k in ({}, dict(thinking=True), dict(enable_thinking=True))} == {"quick"}
    # bos_token has to be known, or this template could not be tried at all
    assert thinking.settle("{{ bos_token + 'x' }}{% generation %}{{ enable_thinking }}{% endgeneration %}", {"bos_token": "<s>"}, False)[1] == "off"


def test_a_run_says_that_thinking_is_off(place):
    made, folder, job, _ = make(place, model(place, QWEN))
    assert made["thinking"] == job["thinking"] == "off" and made["notes"] == [thinking.NOTE]
    assert (folder / "chat_template.jinja").read_text().startswith("{%- set enable_thinking = false %}\n")
    row = api.run("p", made["run"])
    assert (row["thinking"], row["thinkingNote"]) == ("off", thinking.NOTE)

    made, folder, job, _ = make(place, model(place, QWEN), thinking=True)
    assert made["thinking"] == "on" and made["notes"] == [] and (folder / "chat_template.jinja").read_text() == QWEN
    (place / "own.jinja").write_text(QWEN)
    made, folder, job, _ = make(place, model(place, QWEN), chat_template=place / "own.jinja")
    assert made["thinking"] is None and (folder / "chat_template.jinja").read_text() == QWEN

    made, folder, job, _ = make(place, model(place, "{{ messages }}"))
    assert made["thinking"] is None and made["notes"] == [] and (folder / "chat_template.jinja").read_text() == "{{ messages }}"


def test_answers_that_contain_thinking_keep_it_on(place):
    rows = [{"prompt": f"train question {i}", "response": "<think>hm</think>yes"} for i in range(40)]
    (place / "train.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    made, folder, _, _ = make(place, model(place, QWEN))
    assert made["thinking"] == "on" and made["notes"] == [thinking.KEPT] and (folder / "chat_template.jinja").read_text() == QWEN


def test_preference_pairs_get_a_folder_with_the_template(place):
    for part in ("train", "practice"):
        (place / f"{part}.jsonl").write_text("".join(json.dumps({"prompt": f"{part} {i}", "chosen": "a", "rejected": "b"}) + "\n" for i in range(4)))
    line = '\n  HF_HUB_CACHE="$PWD/out/cache/model" "$ENV/bin/trl" dpo --config config.yaml\n'
    _, folder, job, config = make(place, model(place, QWEN), "dpo")
    assert job["linkedModel"] and line in (folder / "run.sh").read_text() and config["model_name_or_path"] == "some/model"
    _, folder, job, _ = make(place, model(place, "{{ messages }}"), "dpo")
    assert not job["linkedModel"] and "out/cache/model" not in (folder / "run.sh").read_text()


class Words:
    """A tokenizer whose tokens are words. <think> and </think> are special here, as in some models."""

    def __init__(self, *known):
        self.words = ["<end>", "<user>", "<bot>", *known]
        self.all_special_ids = list(range(len(self.words)))
        self.eos_token_id = 0

    def get_vocab(self):
        return {w: i for i, w in enumerate(self.words)}

    def encode(self, text, add_special_tokens=False):
        for w in text.split():
            if w not in self.words:
                self.words.append(w)
        return [self.words.index(w) for w in text.split()]

    def decode(self, ids, skip_special_tokens=False):
        return " ".join(self.words[i] for i in ids if not (skip_special_tokens and i in self.all_special_ids))

    def apply_chat_template(self, messages, add_generation_prompt=False, opens=False, **_):
        text = " ".join(f"<{'bot' if m['role'] == 'assistant' else 'user'}> " + ("<think> </think> " if m["role"] == "assistant" and "<think>" in self.words else "") + m["content"] + " <end>" for m in messages)
        return {"input_ids": self.encode(text + (" <bot>" + (" <think>" if self.opens else "") if add_generation_prompt else ""))}

    opens = False


@pytest.fixture
def helper(place):
    spec = importlib.util.spec_from_file_location("answer_template", tools.HERE / "templates/answer.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("said, opens, cut, response, thought", [
    ("<think> hm so </think> WEST <end>", False, False, "WEST", "hm so"),
    ("hm so </think> WEST <end>", True, False, "WEST", "hm so"),
    ("<think> </think> WEST <end>", False, False, "WEST", None),
    ("<think> a </think> b </think> WEST", False, True, "WEST", "a b"),
    ("WEST <end>", False, False, "WEST", None),
    ("<think> hm so", False, True, "", "hm so"),
    ("hm so", True, True, "", "hm so"),
    ("hm so", False, True, "", "hm so"),  # cut off, and thinking is known to be on
    ("hm so <end>", True, False, "", "hm so"),
])
def test_thinking_is_kept_apart(helper, said, opens, cut, response, thought):
    tok = Words("<think>", "</think>")
    tok.opens = opens
    question = [{"role": "user", "content": "what does <think> mean"}]  # a mark in the question is not the model's
    asked = helper.shown(tok, question)
    assert helper.Thinking(tok).split(tok.encode(said), question, asked, cut) == (response, thought)


def test_marks_are_used_only_if_the_model_knows_them(helper):
    tok = Words()
    assert helper.Thinking(tok).split(tok.encode("<think> hm </think> WEST"), ASK, []) == ("<think> hm </think> WEST", None)
    tok = Words("<|channel>", "<channel|>")
    tok.encode = lambda text, add_special_tokens=False: Words.encode(tok, text.replace("<|channel>thought", "<|channel> thought"))
    assert helper.Thinking(tok).split(tok.encode("<|channel>thought hm <channel|> WEST <end>"), ASK, []) == ("WEST", "hm")


def test_a_mark_never_ends_an_answer(helper):
    tok = Words("<think>", "</think>")
    assert helper.stops(tok, [0]) == [0]


def test_a_right_answer_with_thinking(place):
    row = SimpleNamespace(right="<think>hm</think>\nWEST")
    assert answers.same(row, dict(response="WEST")) and answers.same(row, dict(response=row.right)) and not answers.same(row, dict(response="EAST"))
    assert not answers.same(row, dict(response="WEST", capped=True)) and not answers.same(SimpleNamespace(right="x"), dict(response="", capped=True))


def weights(path, **shapes):
    head = json.dumps({"__metadata__": {}, **{k: dict(dtype="BF16", shape=v, data_offsets=[0, 0]) for k, v in shapes.items()}}).encode()
    path.write_bytes(struct.pack("<Q", len(head)) + head)


def test_the_size_picks_the_precision(place):
    folder = model(place, "{{ messages }}")
    small = {"model.embed_tokens.weight": [100, 10], "lm_head.weight": [100, 10]}
    weights(folder / "model.safetensors", **small)
    assert models.parameters(folder) == 2000
    (folder / "config.json").write_text('{"tie_word_embeddings": true}')
    assert models.parameters(folder) == 1000  # the same numbers, stored twice

    def config(size, **options):
        weights(folder / "model.safetensors", x=[size])
        _, _, job, c = make(place, folder, **options)
        assert job["dtype"] == c["dtype"]
        return tuple(c[k] for k in ("use_cpu", "bf16", "dtype", "activation_checkpointing"))

    assert config(596_000_000, device="metal") == (False, False, "float32", False)
    assert config(1_700_000_000, device="metal") == (False, False, "bfloat16", True)
    assert config(1_700_000_000, device="cpu") == (True, False, "float32", False)
    assert config(1_000, device="cuda") == (False, True, "bfloat16", True)
    with pytest.raises(Problem, match="cpu, cuda or metal"):
        config(1_000, device="gpu")


def test_memory_follows_the_same_rule(place):
    assert [round(device.memory(n, "metal") / 1e9, 1) for n in (134_515_008, 595_776_512, 1_700_000_000)] == [2.5, 4.5, 5.5]
    assert device.memory(1_700_000_000, "cpu") > device.memory(1_700_000_000, "cuda")
    found = api.add_model(model(place, "{{ messages }}"))
    assert found["trainingMemory"] == device.memory(found["parameters"])


@pytest.mark.skipif(platform.system() != "Darwin", reason="macOS")
def test_a_job_for_an_nvidia_card_does_not_start_on_a_mac(place):
    made, *_ = make(place, model(place, "{{ messages }}"), device="cuda")
    with pytest.raises(Problem, match="NVIDIA card") as e:
        api.start("p", made["run"])
    assert e.value.code == "not_supported"


def test_a_full_chip_is_one_plain_sentence():
    log = ["RuntimeError: MPS backend out of memory (MPS allocated: 9 GB)."] + ["  File x"] * 30 + ["subprocess.CalledProcessError: died"]
    full = "The graphics chip ran out of memory. Use a smaller batch, shorter rows or a smaller model."
    assert judge.ended([], 1, 10, None, log) == ("failed", "out_of_memory", full)
    metal = ["Insufficient Memory (00000008:kIOGPUCommandBufferCallbackErrorOutOfMemory)"]
    assert judge.ended([dict(step=3, loss=None, notANumber=["loss"])], 0, 10, None, metal)[2] == full
    assert judge.ended([], -15, 10, None, log, "you")[1] == "you"
    assert judge.no_memory("RuntimeError: something") is None


def test_an_old_run_stays_on_the_processor(ft, new, place):
    run = new()["run"]
    ft("run", run)
    file = place / "runs" / run / "job.json"
    job = json.loads(file.read_text())
    assert ask.subject(project=".", run=run)["device"] == job["device"]
    for name in ("device", "dtype", "thinking", "linkedModel"):
        del job[name]
    file.write_text(json.dumps({**job, "device": "cpu"}))  # as version 0.5 wrote it
    old = ask.subject(project=".", run=run, base=True)
    assert (old["device"], old["dtype"]) == ("cpu", "float32")
    bare = ask.subject("some/model", REVISION)
    assert ask.key_of({**old, "adapter": None}) != ask.key_of({**bare, "device": "metal"})


def test_thinking_cannot_be_asked_of_a_run_without_it(place):
    made, *_ = make(place, model(place, QWEN))
    with pytest.raises(Problem, match="trained without thinking"):
        api.ask("hello", project="p", run=made["run"], base=True, thinking=True)


def test_no_practice_loss_yet():
    assert api.practice_text(None) is None and api.practice_text("down") == "practice loss went down"


def test_other_programs_add_their_own_work(place, monkeypatch):
    (place / "other").mkdir()
    (place / "other/__init__.py").write_text("")
    (place / "other/job.py").write_text("def work(task, n):\n    return n + 1\n")
    monkeypatch.setenv("PYTHONPATH", str(place))
    monkeypatch.setitem(tasks.WORK, "mine", "other.job")
    done = api.task(tasks.begin("mine", {}, dict(n=1))["id"], 20)
    assert (done["state"], done["result"]) == ("done", 2) and "module" not in done


def test_a_run_that_was_stopped_elsewhere(ft, new, place):
    folder = place / "runs" / new("--max-steps", 2000)["run"]
    away = place / "away"
    shutil.copytree(folder, away)
    (away / "out").mkdir()
    (away / "out/exit.json").write_text('{"started": 1, "ended": 2, "exitCode": 143}')
    for stopped, why in (("you", "you"), ("time_limit 15", "time_limit"), (None, "killed")):
        assert api.run(".", api.import_job(".", away, stopped)["run"])["endedBy"] == why
    with pytest.raises(Problem, match="Who stopped"):
        api.import_job(".", away, "someone")


def test_quick_steps_share_one_moment():
    """Trackio writes twice a second. Four steps in each group here, so a step takes an eighth of a second."""
    rows = [dict(step=s, loss=1.0, seconds=10 + (s - 1) // 4 * 0.5) for s in range(1, 401)]
    assert judge.step_seconds(rows) == 0.125
    assert judge.seconds_left(rows, [], 1500, 150) == round(1100 * 0.125)
    assert "limit" in judge.too_long(judge.seconds_left(rows, [], 1500, 150), 50, 1)[0]
    slow = [dict(step=s, loss=1.0, seconds=s * 20.0) for s in range(1, 9)]
    assert judge.step_seconds(slow) == 20 and judge.patience(slow, [], dict(stallSeconds=120, stallFactor=10, startSeconds=600)) == 200
    same = [dict(step=s, loss=1.0, seconds=10.0) for s in range(1, 9)]
    assert judge.step_seconds(same) is None and judge.seconds_left(same, [], 100, 10) is None
