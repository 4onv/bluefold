"""Run with a tool's own Python. Keeps one model loaded and answers questions, or counts tokens.

python serve.py engine_trl.py       reads one line of JSON per question, writes one line per answer
python serve.py count REQUEST OUT   counts the tokens of many questions, without loading a model
"""

import importlib
import json
import os
import sys
import time
from pathlib import Path

import answer

# Only our own lines go to the caller. Whatever a library prints goes to the log.
OUT = os.fdopen(os.dup(1), "w", encoding="utf-8")
os.dup2(2, 1)


def say(value):
    OUT.write(json.dumps(value, ensure_ascii=False) + "\n")
    OUT.flush()


def count(request, target):
    r = json.loads(Path(request).read_text(encoding="utf-8"))
    tok = answer.tokenizer(r["base"], r["template"])
    result = []
    for n, row in enumerate(r["questions"], 1):
        if row.get("answer"):
            size = len(answer.whole(tok, row["messages"] + [{"role": "assistant", "content": row["answer"]}]))
        else:
            size = len(answer.shown(tok, row["messages"]))
        result.append([row["id"], size])
        if n % 200 == 0:
            say({"done": n})
    Path(target).write_text(json.dumps(result), encoding="utf-8")


def serve(engine):
    spec = json.loads(sys.stdin.readline())
    tok = answer.tokenizer(spec["base"], spec["template"])
    more = {"target": spec["target"]} if engine == "engine_mlx" else {"dtype": spec.get("dtype")}
    model = importlib.import_module(engine).Engine(spec["base"], spec["device"], spec["template"], spec["adapter"], **more)
    end, apart = answer.stops(tok, model.end), answer.Thinking(tok)
    say({"ready": True})
    for line in sys.stdin:  # ends when the caller is gone
        q = json.loads(line)
        ids = answer.shown(tok, q["messages"])
        if spec["maxTokens"] and len(ids) + q["limit"] > spec["maxTokens"]:
            say({"tooLong": len(ids)})
            continue
        began = time.monotonic()
        made = model.answer(ids, q["limit"], end, q["base"])
        ms = round(1000 * (time.monotonic() - began))
        capped = made[-1] not in end
        response, thought = apart.split(made, q["messages"], ids, capped and spec.get("thinking") == "on")
        say({"response": response, "thinking": thought, "tokens": len(made), "inputTokens": len(ids),
             "capped": capped, "ms": ms})


if __name__ == "__main__":
    if sys.argv[1] == "count":
        count(*sys.argv[2:4])
    else:
        serve(sys.argv[1].removesuffix(".py"))
