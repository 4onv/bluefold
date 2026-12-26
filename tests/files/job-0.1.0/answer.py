"""Answer questions with the trained model, using the tool's own environment.

python answer.py practice [--base]   writes answers/practice.jsonl (or practice-before.jsonl)
python answer.py --check             checks that training and answering show the model the same text
"""

import datetime
import hashlib
import json
import os
import sys
import time
from pathlib import Path

# Stay offline, also when this file is run by hand. To let the base model be downloaded: HF_HUB_OFFLINE=0
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

JOB = json.loads(Path("job.json").read_text(encoding="utf-8")) if Path("job.json").is_file() else {}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def tokenizer(base=None, template=None):
    from transformers import AutoTokenizer

    base = base or JOB["base"]
    tok = AutoTokenizer.from_pretrained(base["model"], revision=base["revision"])
    template = template or Path("chat_template.jinja").read_text(encoding="utf-8")
    if JOB.get("method") == "dpo" and not JOB.get("linkedModel") and tok.chat_template != template:
        sys.exit("TRL's DPO uses the model's own chat template, which differs from chat_template.jinja.")
    tok.chat_template = template
    return tok


def linked(target="out/cache/model"):
    """TRL's DPO takes the chat template from the model's own folder. This one, laid out like the Hugging Face cache, has links
    to the pinned model and the template of this run. run.sh shows it to TRL under the model's real name."""
    from huggingface_hub import snapshot_download
    from transformers import AutoTokenizer

    base = JOB["base"]
    source = Path(snapshot_download(base["model"], revision=base["revision"], allow_patterns=["*.json", "*.safetensors", "*.jinja", "*.txt", "*.model"]))
    target = Path(target) / ("models--" + base["model"].replace("/", "--")) / "snapshots" / base["revision"]
    target.mkdir(parents=True)
    for file in source.iterdir():
        if file.is_file() and file.name != "chat_template.jinja" and not file.name.startswith("."):
            (target / file.name).symlink_to(file.resolve())
    template = Path("chat_template.jinja").read_text(encoding="utf-8")
    (target / "chat_template.jinja").write_text(template, encoding="utf-8")
    if AutoTokenizer.from_pretrained(str(target)).chat_template != template:
        sys.exit("TRL's DPO would not use the chat template of this run.")


def turns(question):
    raw = question.get("input", question.get("messages"))
    system = [{"role": "system", "content": JOB["systemPrompt"]}] if JOB["systemPrompt"] else []
    return raw, system + ([{"role": "user", "content": raw}] if isinstance(raw, str) else raw)


def shown(tok, messages):
    """What the model sees before it answers."""
    return tok.apply_chat_template(messages, add_generation_prompt=True, tokenize=True, return_dict=True)["input_ids"]


def whole(tok, messages):
    return tok.apply_chat_template(messages, tokenize=True, return_dict=True)["input_ids"]


def trained(row):
    """(question, answers) of one training row, in either tool's format."""
    if "messages" in row:
        said = [{"role": m["role"], "content": m["content"]} for m in row["messages"]]
        return said[:-1], [said[-1:]]
    return row["prompt"], [row[k] for k in ("completion", "chosen", "rejected") if k in row]


def check():
    tok = tokenizer()
    longest, seen = 0, {}
    for part in ("train", "validation"):
        seen[part] = []
        for n, row in enumerate(rows(f"data/{part}.jsonl"), 1):
            prompt, answers = trained(row)
            start = shown(tok, prompt)
            seen[part].append(start)
            for answer in answers:
                ids = whole(tok, prompt + answer)
                longest = max(longest, len(ids))
                if ids[: len(start)] != start or len(ids) == len(start):
                    sys.exit(f"data/{part}.jsonl, row {n}: the chat template shows a different text when training than when answering.")
                if len(ids) > JOB["limits"]["maxLength"]:
                    sys.exit(f"data/{part}.jsonl, row {n} has {len(ids)} tokens. The limit is {JOB['limits']['maxLength']}. Nothing was cut; raise --max-length.")
    asked = [shown(tok, turns(q)[1]) for q in rows("questions/practice.jsonl")]
    if asked != seen["validation"]:
        sys.exit("The practice questions are not the same text as the practice rows.")
    result = {"sameText": True, "rows": sum(map(len, seen.values())), "longestTokens": longest}
    Path("out").mkdir(exist_ok=True)
    Path("out/check.json").write_text(json.dumps(result) + "\n")
    if JOB.get("linkedModel"):
        linked()
    print("Checked: training and answering show the model the same text.", result)


class Thinking:
    """Keeps what a model thinks apart from its answer, by the tokens around the thinking. Only those this model knows are used.
    https://github.com/ml-explore/mlx-lm/blob/v0.32.2/mlx_lm/tokenizer_utils.py (_infer_thinking, _infer_structural_markers)"""

    def __init__(self, tok):
        self.tok, self.start, self.end, self.drop = tok, None, None, []
        vocab = tok.get_vocab()
        encode = lambda text: tok.encode(text, add_special_tokens=False)  # noqa: E731
        for start, end in (("<think>", "</think>"), ("<longcat_think>", "</longcat_think>"), ("<|think:start|>", "<|think:end|>")):
            if start in vocab and end in vocab:
                self.start, self.end = [vocab[start]], [vocab[end]]
                return
        if "<|channel>" in vocab and "<channel|>" in vocab:
            self.start, self.end = encode("<|channel>thought"), encode("<channel|>")
        elif all(t in vocab for t in ("<|open|>", "<|close|>", "<|sep|>", "<|end_of_msg|>")):
            self.start, self.end = encode("<|open|>think<|sep|>"), encode("<|close|>think<|sep|>")
            self.drop = [encode(t) for t in ("<|open|>response<|sep|>", "<|close|>response<|sep|>", "<|close|>message<|sep|>")]

    @staticmethod
    def last(ids, mark):
        """Where the last `mark` begins, or -1."""
        return next((i for i in range(len(ids) - len(mark), -1, -1) if ids[i : i + len(mark)] == mark), -1)

    def text(self, ids):
        for mark in self.drop + ([self.start, self.end] if self.start else []):
            while (at := self.last(ids, mark)) >= 0:
                ids = ids[:at] + ids[at + len(mark) :]
        return self.tok.decode(ids, skip_special_tokens=True).strip()

    def opened(self, messages, asked):
        """Does the template itself open the thinking, after the question? A marker inside the question does not count."""
        if self.last(asked, self.start) <= self.last(asked, self.end):
            return False
        question = self.tok.apply_chat_template(messages, add_generation_prompt=False, tokenize=True, return_dict=True)["input_ids"]
        added = asked[len(os.path.commonprefix([asked, question])) :]
        return self.last(added, self.start) > self.last(added, self.end)

    def split(self, made, messages, asked, cut=False):
        """(answer, thinking or None). `made` are the new tokens, `asked` the tokens of the question.
        `cut`: cut off, and thinking is on. Some models think without writing the first mark, so then no mark means still thinking."""
        if not self.start:
            return self.tok.decode(made, skip_special_tokens=True).strip(), None
        if (at := self.last(made, self.end)) >= 0:
            return self.text(made[at + len(self.end) :]), self.text(made[:at]) or None
        if cut or self.last(made, self.start) >= 0 or self.opened(messages, asked):
            return "", self.text(made) or None  # it never came to an answer
        return self.text(made), None


def stops(tok, ids):
    """The usual end tokens, plus the one this template puts after an answer."""
    ids = set(ids if isinstance(ids, list) else [ids]) | {tok.eos_token_id}
    ask = [{"role": "user", "content": "a"}]
    after = whole(tok, ask + [{"role": "assistant", "content": "b"}])[len(shown(tok, ask)) :]
    known = Thinking(tok)
    marks = {i for mark in (known.start, known.end, *known.drop) for i in mark or []}  # in some models these are special tokens too
    ids |= set([i for i in after if i in tok.all_special_ids and i not in marks][:1])
    return sorted(i for i in ids if i is not None)


def adapter_file():
    return next(f for f in (Path("out/adapter_model.safetensors"), Path("out/adapters.safetensors")) if f.is_file())


def answer(part, base):
    from engine import Engine

    tok = tokenizer()
    more = {"dtype": JOB["dtype"]} if JOB.get("dtype") else {}
    model = Engine(JOB["base"], JOB["device"], tok.chat_template, None if base else "out", **more)
    apart = Thinking(tok)
    name = f"{JOB['base']['model']}@{JOB['base']['revision'][:12]}"
    if not base:
        name += "+" + hashlib.sha256(adapter_file().read_bytes()).hexdigest()[:12]
    end = stops(tok, model.end)
    limit = JOB["limits"]["maxNewTokens"]
    config = {"model": name, "endpoint": "local", "temperature": 0, "maxTokens": limit, "limitParameter": "max_tokens",
              "promptHash": digest(JOB["systemPrompt"] or "")}

    target = Path("answers") / f"{part}{'-before' if base else ''}.jsonl"
    target.parent.mkdir(exist_ok=True)
    done = {}
    if target.exists():
        # Continue after an interruption. Drop a half-written last line, and answers from another model.
        for line in target.read_text(encoding="utf-8").splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                break
            if all(record["meta"].get(k) == v for k, v in config.items()):
                done[record["id"]] = line
        part_file = target.with_suffix(".part")
        part_file.write_text("".join(line + "\n" for line in done.values()), encoding="utf-8")
        os.replace(part_file, target)
    questions = rows(f"questions/{part}.jsonl")
    with target.open("a", encoding="utf-8") as out:
        for n, question in enumerate(questions, 1):
            if question["id"] in done:
                continue
            raw, messages = turns(question)
            ids = shown(tok, messages)
            began = time.monotonic()
            made = model.answer(ids, limit, end)
            ms = round((time.monotonic() - began) * 1000)
            capped = made[-1] not in end
            response, thought = apart.split(made, messages, ids, capped and JOB.get("thinking") == "on")
            record = {
                "id": question["id"],
                "response": response,
                "thinking": thought,
                "tokens": len(made),
                "inputTokens": len(ids),
                "ms": ms,
                "finishReason": "length" if capped else "stop",
                "capped": capped,
                "purpose": "comparison_only",
                "notice": "For comparison only. Never use for training.",
                "meta": {**config, "inputHash": digest(raw), "date": datetime.datetime.now(datetime.UTC).isoformat()},
            }
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
            print(f"answered {n} / {len(questions)}", flush=True)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--base"]
    if args == ["--check"]:
        check()
    elif len(args) == 1 and args[0] in ("practice", "test"):
        answer(args[0], "--base" in sys.argv)
    else:
        sys.exit(__doc__)
