"""Record answers from a local GGUF file or an OpenAI-compatible model server."""

import argparse
import hashlib
import json
import math
import os
import re
import urllib.error
import urllib.request
from functools import partial
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlsplit

QUESTIONS = Path(__file__).with_name("questions.json")
SYSTEM = (
    "Solve the word problem. Write a short calculation, then end with 'Answer: ' and "
    "the integer answer alone. Keep your work under 80 words."
)
EXAMPLE = [
    {"role": "user", "content": "A van carries 7 boxes of 8 cups. If 2 cups break, how many are intact?"},
    {"role": "assistant", "content": "7 × 8 = 56 cups. Removing the broken cups leaves 56 − 2 = 54.\nAnswer: 54"},
]
SETTINGS = dict(max_tokens=256, top_p=0.95, top_k=40, repeat_penalty=1.0)


def parse_answer(text):
    """Read a labeled integer at the end. Missing or malformed final answers abstain."""
    match = re.search(r"\banswer:\s*(-?[0-9]{1,12})\.?\s*\Z", text.replace("**", ""), re.I)
    return int(match[1]) if match else None


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def remote_client(args, settings):
    """Keep the server address and bearer token out of the recording and diagnostics."""
    try:
        url = urlsplit(args.base_url)
        loopback = re.fullmatch(r"(localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?", url.netloc, re.I)
        valid = (url.scheme == "https" or (url.scheme == "http" and loopback)) and url.hostname and url.port != 0
    except ValueError:
        valid = False
    if not valid or re.search(r"[\s\x00-\x1f\x7f?#\\]", args.base_url) or "@" in url.netloc or "%" in url.netloc:
        raise ValueError("Use an HTTPS API base URL without credentials, query or fragment. HTTP is for loopback only.")
    if url.path.rstrip("/").endswith("/chat/completions"):
        raise ValueError("Supply the API base URL without /chat/completions.")
    if args.key_env is not None and not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", args.key_env):
        raise ValueError("Give --key-env the name of an environment variable.")
    if args.dry_run:
        return
    key = os.environ.get(args.key_env, "").strip() if args.key_env else None
    if args.key_env and not re.fullmatch(r"[!-~]+", key):
        raise ValueError("Set the selected key environment variable to a valid server token.")
    direct = [urllib.request.ProxyHandler({})] if loopback else []
    opener = urllib.request.build_opener(NoRedirect, *direct)
    endpoint = args.base_url.rstrip("/") + "/chat/completions"

    def complete(**params):
        body = dict(model=args.model, stream=False, **settings, **params)
        request = urllib.request.Request(endpoint, json.dumps(body).encode(), {"Content-Type": "application/json"})
        if key:
            request.add_unredirected_header("Authorization", f"Bearer {key}")
        try:
            with opener.open(request, timeout=args.timeout) as response:
                return json.loads(response.read(2_000_000))
        except urllib.error.HTTPError as exc:
            exc.close()
            raise ValueError(f"Model server returned HTTP {exc.code}. Check its address, credentials and model settings.") from None
        except (OSError, HTTPException, ValueError, RecursionError):
            raise ValueError("No valid JSON response. Check the connection, timeout and model server.") from None

    return complete


def generate(complete, question, seed, temperature):
    messages = [{"role": "system", "content": SYSTEM}, *EXAMPLE, {"role": "user", "content": question}]
    result = complete(messages=messages, seed=seed, temperature=temperature)
    try:
        text = result["choices"][0]["message"]["content"]
        usage = result["usage"]
        prompt, completion = usage["prompt_tokens"], usage["completion_tokens"]
    except (KeyError, IndexError, TypeError):
        raise ValueError("The server must return chat completions with prompt_tokens and completion_tokens in usage.") from None
    if not isinstance(text, str) or any(type(n) is not int or not 0 <= n < 2**53 for n in (prompt, completion)):
        raise ValueError("Expected a text reply and nonnegative integer token counts.")
    return dict(answer=parse_answer(text), input=prompt, output=completion)


def record(args):
    if args.output.exists() or args.output.is_symlink() or not args.output.parent.is_dir():
        raise ValueError("Choose a new output file in an existing folder.")
    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    if not isinstance(questions, list) or not 1 <= len(questions) <= 5000:
        raise ValueError("Supply a list of 1 to 5,000 questions.")
    seen = set()
    for case in questions:
        if (not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"].strip()
                or len(case["id"]) > 80 or case["id"].strip() in seen or not isinstance(case.get("question"), str)
                or not case["question"].strip() or len(case["question"]) > 16000
                or type(case.get("expected")) is not int or abs(case["expected"]) >= 2**53):
            raise ValueError("Each case needs a unique id, a question and an integer reference answer.")
        seen.add(case["id"].strip())
    recording = dict(
        system=SYSTEM, example=EXAMPLE, greedyTemperature=0, sampleTemperature=0.7,
        seedRule="1000 + 10 * zero-based question index + draw (0 for greedy, 1 through 7 for samples)", cases=[],
    )
    if args.base_url is not None:
        if not math.isfinite(args.timeout) or not 0 < args.timeout <= 86400:
            raise ValueError("Choose a timeout above 0 and up to 86400 seconds.")
        if (not args.model.strip() or len(args.model) > 1000 or Path(args.model).is_absolute()
                or args.model.startswith(("./", "../", "~/")) or re.search(r"[\s<>\x60\\\x00-\x1f\x7f]", args.model)):
            raise ValueError("Supply the model ID served by the remote endpoint.")
        settings = dict(max_tokens=SETTINGS["max_tokens"], top_p=SETTINGS["top_p"])
        complete = remote_client(args, settings)
        recording.update(model=args.model, runtime="OpenAI-compatible chat completions", settings=settings)
        print("The server receives the system prompt, worked example, questions, model ID and sampling settings.")
        print("Reference answers stay local. The provider may charge for calls.")
    print(f"{args.model} · {len(questions)} questions · {8 * len(questions)} calls", flush=True)
    if args.dry_run:
        print("Dry run complete. No model loaded, no requests sent and no files created.")
        return
    if args.base_url is None:
        import llama_cpp

        with Path(args.model).open("rb") as f:
            digest = hashlib.file_digest(f, "sha256").hexdigest()
        model = llama_cpp.Llama(model_path=args.model, n_ctx=1024, n_gpu_layers=args.gpu_layers, verbose=False)
        complete = partial(model.create_chat_completion, **SETTINGS)
        recording.update(model=model.metadata.get("general.name", "Local GGUF"), sha256=digest,
                         runtime=f"llama-cpp-python {llama_cpp.__version__}", settings=SETTINGS)
    for index, case in enumerate(questions):
        seed = 1000 + 10 * index
        greedy = generate(complete, case["question"], seed, recording["greedyTemperature"])
        samples = [generate(complete, case["question"], seed + j, recording["sampleTemperature"]) for j in range(1, 8)]
        recording["cases"].append(dict(id=case["id"], question=case["question"], expected=case["expected"],
                                       greedy=greedy, samples=samples))
        print(case["id"], greedy["answer"], [s["answer"] for s in samples], flush=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(recording, out, ensure_ascii=False, indent=2)
        out.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", help="Local GGUF file or served model ID with --base-url")
    parser.add_argument("output", type=Path, help="New JSON file for the replay")
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--gpu-layers", type=int, default=-1, help="Local GGUF only. Use 0 for CPU inference")
    mode.add_argument("--base-url", help="OpenAI-compatible API base, e.g. https://gpu.example.org/v1")
    parser.add_argument("--key-env", help="Environment variable holding the server token")
    parser.add_argument("--timeout", type=float, default=120, help="Timeout in seconds per server call (default 120)")
    parser.add_argument("--dry-run", action="store_true", help="Preview the request count without running inference")
    args = parser.parse_args(argv)
    if args.key_env is not None and args.base_url is None:
        parser.error("--key-env requires --base-url.")
    try:
        record(args)
    except ImportError:
        parser.error("Install llama-cpp-python for local GGUF files.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
