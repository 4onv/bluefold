"""The training of this run, with ms-swift.

python train.py before    makes the tokens of every row, and gets the base model if this computer may go online
python train.py train     trains as config.yaml says, without internet
"""

import json
import os
import sys
from pathlib import Path

JOB = json.loads(Path("job.json").read_text(encoding="utf-8"))
CACHE = Path("out/cache")
KEPT = ("*.json", "*.safetensors", "*.jinja", "*.txt", "*.model")


def before():
    """ms-swift makes the tokens itself and has no way to take ready ones. So its rows hold only a name, and its template looks
    the tokens up by that name."""
    from answer import rows, shown, tokenizer, trained, whole

    tok, tokens = tokenizer(), {}
    CACHE.mkdir(parents=True, exist_ok=True)
    for part in ("train", "validation"):
        lines = []
        for n, row in enumerate(rows(f"data/{part}.jsonl")):
            question, answers = trained(row)
            start, names = len(shown(tok, question)), [f"{part}-{n}-{k}" for k in range(len(answers))]
            tokens |= {name: [start, whole(tok, question + said)] for name, said in zip(names, answers, strict=True)}
            line = dict(messages=[dict(role="user", content=str(n)), dict(role="assistant", content=names[0])])
            lines.append(json.dumps(line | dict(rejected_response=names[1]) if len(names) == 2 else line))
        (CACHE / f"{part}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (CACHE / "tokens.json").write_text(json.dumps(tokens), encoding="utf-8")
    model()


def model():
    """ms-swift always lets a model run its own Python code. This folder has the model without any, and without the lines that ask for it."""
    from huggingface_hub import constants, snapshot_download

    base = JOB["base"]
    source = Path(snapshot_download(base["model"], revision=base["revision"], allow_patterns=list(KEPT), ignore_patterns=["*/*", "consolidated*"],
                                    local_files_only=constants.HF_HUB_OFFLINE))
    target = CACHE / base["model"].split("/")[-1]
    target.mkdir()
    for file in source.iterdir():
        if not file.is_file() or not any(file.match(p) for p in KEPT) or file.name.startswith((".", "consolidated")):
            continue
        said = json.loads(file.read_text(encoding="utf-8")) if file.name.endswith("config.json") else {}
        if said.pop("auto_map", None):
            (target / file.name).write_text(json.dumps(said, indent=2), encoding="utf-8")
        else:
            (target / file.name).symlink_to(file.resolve())


def train():
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", MODELSCOPE_CACHE=str((CACHE / "modelscope").resolve()))
    if JOB["device"] == "cuda":
        os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")  # one card, also when there are several
    elif JOB["device"] == "cpu":
        os.environ["CUDA_VISIBLE_DEVICES"] = ""  # ms-swift takes a card whenever it sees one
    else:
        os.environ["HF_DEACTIVATE_ASYNC_LOAD"] = "1"  # PyTorch can crash when several threads load onto the chip of a Mac
    import torch
    import yaml
    from swift.arguments import RLHFArguments, SftArguments
    from swift.model import Model, ModelGroup, ModelMeta, register_model
    from swift.pipelines.train.rlhf import SwiftRLHF
    from swift.pipelines.train.sft import SwiftSft
    from swift.template import Template, TemplateMeta, register_template

    tokens = json.loads((CACHE / "tokens.json").read_text(encoding="utf-8"))
    arguments, pipeline = (RLHFArguments, SwiftRLHF) if JOB["method"] == "dpo" else (SftArguments, SwiftSft)

    class Prepared(Template):
        def _encode(self, inputs):
            start, ids = tokens[inputs.messages[-1]["content"]]
            return dict(input_ids=list(ids), labels=[-100] * start + ids[start:], loss_scale=None)

    class Run(pipeline):
        def train(self, trainer):
            if getattr(torch, JOB["dtype"]) not in {p.dtype for p in self.model.parameters() if not p.requires_grad}:
                sys.exit(f"ms-swift did not load the model in {JOB['dtype']}.")
            result = super().train(trainer)
            trainer.save_model("out")
            return result

    register_template(TemplateMeta("bluefold", prefix=[], prompt=["{{QUERY}}"], chat_sep=None, suffix=[], template_cls=Prepared))
    # ms-swift takes the first entry with this name, so this one counts only for models it does not know.
    register_model(ModelMeta("bluefold", [ModelGroup([Model(hf_model_id=JOB["base"]["model"])])], template="bluefold"))
    Run(arguments(**yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8")))).main()

    about = Path("out/adapter_config.json")
    about.write_text(json.dumps(json.loads(about.read_text(encoding="utf-8")) | dict(base_model_name_or_path=JOB["base"]["model"]), indent=2), encoding="utf-8")


if __name__ == "__main__":
    steps = dict(before=before, train=train)
    if len(sys.argv) != 2 or sys.argv[1] not in steps:
        sys.exit(__doc__)
    steps[sys.argv[1]]()
