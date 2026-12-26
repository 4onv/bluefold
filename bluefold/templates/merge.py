"""Run with a tool's own Python. A base model and what was trained on it become one model in one folder.

python merge.py SPEC.json

A few practice questions are answered before and after, because merging rounds numbers and can change an answer.
"""

import gc
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SPEC = {}
TOKENIZER = ("tokenizer_config.json", "special_tokens_map.json", "added_tokens.json", "tokenizer.model", "vocab.json", "merges.txt", "vocab.txt", "tekken.json")


def ask(base, adapter):
    import answer

    more = {"target": SPEC["links"]} if SPEC["engine"] == "engine_mlx" else {"dtype": SPEC["dtype"]}
    tok = answer.tokenizer(base if "folder" not in base else {"model": base["folder"], "revision": None}, SPEC["template"])
    model = importlib.import_module(SPEC["engine"]).Engine(base, SPEC["device"], SPEC["template"], adapter, **more)
    end = answer.stops(tok, model.end)
    made = [model.answer(answer.shown(tok, q), SPEC["limit"], end) for q in SPEC["questions"]]
    del model
    gc.collect()
    return made


def merge_mlx():
    """https://github.com/ml-explore/mlx-lm/blob/v0.32.2/mlx_lm/fuse.py"""
    base = importlib.import_module("engine_mlx").folder_for(SPEC["base"], SPEC["template"], SPEC["links"])
    small = "quantization" in json.loads((Path(base) / "config.json").read_text(encoding="utf-8"))
    # A model in fewer bits is written out in full: only MLX-LM reads its short form, and rounding again would lose part of the training.
    subprocess.run([sys.executable, "-m", "mlx_lm", "fuse", "--model", base, "--adapter-path", SPEC["adapter"], "--save-path", SPEC["target"], *(["--dequantize"] if small else [])], check=True)


def merge_trl():
    """https://github.com/huggingface/peft/blob/main/docs/source/developer_guides/model_merging.md"""
    import answer
    from peft import PeftModel
    from transformers import AutoConfig, AutoModelForCausalLM

    model = AutoModelForCausalLM.from_pretrained(SPEC["base"]["model"], revision=SPEC["base"]["revision"], dtype="auto")
    PeftModel.from_pretrained(model, SPEC["adapter"]).merge_and_unload().save_pretrained(SPEC["target"])
    answer.tokenizer(SPEC["base"], SPEC["template"]).save_pretrained(SPEC["target"])
    keep_settings(Path(SPEC["source"]), Path(SPEC["target"]), lambda folder: AutoConfig.from_pretrained(str(folder)).to_dict())


# Training with LoRA changes numbers, not how a model is read. So the files that say this stay the base model's own, and every program
# that reads the base model reads this one too. The training tools write them in the way of Transformers 5, which version 4 cannot read:
# llama.cpp's converter, which pins it, stops at `extra_special_tokens`, and others take 10000 for a `rope_theta` they do not find.


def keep_tokenizer(source, target):
    """All but tokenizer.json, which is the tokenizer itself: there the one this run was trained with counts."""
    for name in (*TOKENIZER, *(() if (target / "tokenizer.json").exists() else ("tokenizer.json",))):
        if (source / name).is_file():
            shutil.copyfile(source / name, target / name)


def keep_settings(source, target, read):
    """Only if both files mean the same. They do not when a part of the base model or its short form was left behind."""
    old, new = ({k: v for k, v in read(folder).items() if k not in ("_name_or_path", "transformers_version")} for folder in (source, target))
    if old == new:
        shutil.copyfile(source / "config.json", target / "config.json")


def ollama(tok):
    """The chat template in the language of Ollama's Modelfile, or None. Ollama does not take it over from a model in this format:
    https://github.com/ollama/ollama/blob/v0.40.26/docs/template.mdx"""
    try:
        tok.apply_chat_template([{"role": "system", "content": "a"}, {"role": "user", "content": "b"}], add_generation_prompt=True, tokenize=False)
        system = True
    except Exception:  # noqa: BLE001 - some templates refuse a system message, each with an error of its own
        system = False
    try:
        return in_go(tok, system)
    except Exception as e:  # noqa: BLE001 - or they ask for something we do not have
        print(f"No template for Ollama: {type(e).__name__}: {e}")
        return None


def in_go(tok, system):
    """What stands around each kind of turn is found by rendering a short conversation. It counts only if other conversations then come out the same."""

    def text(*turns, ask=True):
        return tok.apply_chat_template([{"role": r, "content": c} for r, c in turns], add_generation_prompt=ask, tokenize=False)

    talk = [("system", "FTsystemFT"), ("user", "FTuserFT"), ("assistant", "FTassistantFT"), ("user", "FTnextFT")][not system :]
    marks, hello = [c for _, c in talk], ("user", "FTuserFT")
    whole, alone, closed = text(*talk), text(hello), text(hello, ask=False)
    if any(whole.count(m) != 1 for m in marks) or alone.count(hello[1]) != 1:
        return None
    *start, second, third, end = re.split("|".join(marks), whole)
    head, tail = alone.split(hello[1])
    over = closed.split(hello[1])[1]  # what ends a question
    if tail != end or not end.startswith(over) or not second.startswith(over):
        return None
    user = os.path.commonprefix([x[::-1] for x in (*start[1:], third, head)])[::-1].removeprefix(over)
    before, after = dict(user=user, assistant=second[len(over) :]), dict(user=over, assistant=third.removesuffix(user))
    if system:
        before, after = dict(system=start[0], **before), dict(system=start[1].removesuffix(user), **after)
    begin, ask = head.removesuffix(user), end[len(over) :]
    tries = [talk, talk[:-2], talk[-3:], talk[-3:-2], [*talk, *talk[-2:]], *([(m["role"], m["content"]) for m in q] for q in SPEC["questions"])]
    for q in tries:
        if ("" if q[0][0] == "system" else begin) + "".join(before[r] + c + after[r] for r, c in q) + ask != text(*q):
            return None
    if tok.bos_token and getattr(tok, "add_bos_token", False):  # Ollama puts this token in front by itself
        first = [k for k in ("system", *(() if begin else ("user",))) if k in before]
        begin, before = begin.removeprefix(tok.bos_token), {k: v.removeprefix(tok.bos_token) if k in first else v for k, v in before.items()}
    if any("{{" in x or '"""' in x for x in (*before.values(), *after.values(), begin, ask)) or ask.endswith('"'):
        return None
    parts = "{{ else if ".join(f'eq .Role "{r}" }}}}{before[r]}{{{{ .Content }}}}{after[r]}' for r in before)
    opening = '{{ if ne (index .Messages 0).Role "system" }}' + begin + "{{ end }}" if begin else ""
    return f"{opening}{{{{ range .Messages }}}}{{{{ if {parts}{{{{ end }}}}{{{{ end }}}}{ask}"


def ends(tok):
    """Every program that serves the model has to know where an answer ends. Some base models do not list the token this template uses."""
    import answer

    file = Path(SPEC["target"]) / "generation_config.json"
    given = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {}
    known = given.get("eos_token_id")
    if known is None:
        known = json.loads((file.parent / "config.json").read_text(encoding="utf-8")).get("eos_token_id")
    known = known if isinstance(known, list) else [known]
    found = answer.stops(tok, [k for k in known if k is not None])
    if set(found) - set(known):
        file.write_text(json.dumps({**given, "eos_token_id": found}, indent=2) + "\n", encoding="utf-8")


def main():
    from transformers import AutoTokenizer

    target = Path(SPEC["target"])
    print("Asking the trained model", flush=True)
    before = ask(SPEC["base"], SPEC["adapter"])
    print("Making one model", flush=True)
    merge_mlx() if SPEC["engine"] == "engine_mlx" else merge_trl()
    keep_tokenizer(Path(SPEC["source"]), target)
    # Some programs look for the chat template in one of these files, some in the other.
    file = target / "tokenizer_config.json"
    file.write_text(json.dumps({**json.loads(file.read_text(encoding="utf-8")), "chat_template": SPEC["template"]}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (target / "chat_template.jinja").write_text(SPEC["template"], encoding="utf-8")
    tok = AutoTokenizer.from_pretrained(str(target))
    if tok.chat_template != SPEC["template"]:
        sys.exit("The new folder does not keep the chat template of this run.")
    ends(tok)
    print("Asking the new model", flush=True)
    after = ask({"folder": str(target)} if SPEC["engine"] == "engine_mlx" else {"model": str(target), "revision": None}, None)
    Path(SPEC["result"]).write_text(json.dumps({"questions": len(before), "same": sum(a == b for a, b in zip(before, after, strict=True)), "ollama": ollama(tok)}), encoding="utf-8")


if __name__ == "__main__":
    SPEC.update(json.loads(Path(sys.argv[1]).read_text(encoding="utf-8")))
    sys.path.insert(0, SPEC["templates"])  # the engine's way of loading a model and asking it
    main()
