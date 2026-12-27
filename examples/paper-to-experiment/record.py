"""Make a new recording with a local GGUF model. The browser replay needs no model."""

import argparse
import hashlib
import json
import re
from pathlib import Path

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


def generate(model, question, seed, temperature):
    messages = [{"role": "system", "content": SYSTEM}, *EXAMPLE, {"role": "user", "content": question}]
    result = model.create_chat_completion(messages=messages, seed=seed, temperature=temperature, **SETTINGS)
    choice = result["choices"][0]
    answer = parse_answer(choice["message"]["content"] or "")
    usage = result["usage"]
    return dict(answer=answer, input=usage["prompt_tokens"], output=usage["completion_tokens"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path, help="Path to a local chat model in GGUF format")
    parser.add_argument("output", type=Path, help="New JSON file for the replay")
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    parser.add_argument("--gpu-layers", type=int, default=-1, help="Use 0 for CPU only")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new output file.")
    import llama_cpp

    questions = json.loads(args.questions.read_text(encoding="utf-8"))
    with args.model.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    model = llama_cpp.Llama(model_path=str(args.model), n_ctx=1024, n_gpu_layers=args.gpu_layers, verbose=False)
    recording = dict(
        model=model.metadata.get("general.name", "Local GGUF"), sha256=digest, runtime=f"llama-cpp-python {llama_cpp.__version__}",
        system=SYSTEM, example=EXAMPLE, settings=SETTINGS, greedyTemperature=0, sampleTemperature=0.7,
        seedRule="1000 + 10 * zero-based question index + draw (0 for greedy, 1 through 7 for samples)", cases=[],
    )
    for index, case in enumerate(questions):
        seed = 1000 + 10 * index
        greedy = generate(model, case["question"], seed, recording["greedyTemperature"])
        samples = [generate(model, case["question"], seed + j, recording["sampleTemperature"]) for j in range(1, 8)]
        recording["cases"].append(dict(**case, greedy=greedy, samples=samples))
        print(case["id"], greedy["answer"], [s["answer"] for s in samples], flush=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(recording, out, ensure_ascii=False, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
