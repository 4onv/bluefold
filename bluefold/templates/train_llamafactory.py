"""The training of this run, with LlamaFactory.

python train.py before    makes the tokens of every row, and gets the base model if this computer may go online
python train.py train     trains as config.yaml says, without internet
"""

import json
import os
import sys
from pathlib import Path

JOB = json.loads(Path("job.json").read_text(encoding="utf-8"))
TOKENS = "out/cache/tokens"


def tokens(tok, row):
    """One row as LlamaFactory has it after its own preparation:
    https://github.com/hiyouga/LlamaFactory/tree/v0.9.5/src/llamafactory/data/processor (supervised.py, pairwise.py)"""
    from answer import shown, trained, whole

    question, answers = trained(row)
    start, made = len(shown(tok, question)), dict(images=None, videos=None, audios=None)
    for name, said in zip(("chosen_", "rejected_") if len(answers) == 2 else ("",), answers, strict=True):
        ids = whole(tok, question + said)
        made |= {f"{name}input_ids": ids, f"{name}attention_mask": [1] * len(ids), f"{name}labels": [-100] * start + ids[start:]}
    return made


def before():
    from answer import rows, tokenizer
    from datasets import Dataset, DatasetDict
    from huggingface_hub import constants, snapshot_download

    base, tok = JOB["base"], tokenizer()
    DatasetDict({part: Dataset.from_list([tokens(tok, row) for row in rows(f"data/{part}.jsonl")]) for part in ("train", "validation")}).save_to_disk(TOKENS)
    snapshot_download(base["model"], revision=base["revision"], allow_patterns=["*.json", "*.safetensors", "*.jinja", "*.txt", "*.model"], ignore_patterns=["*/*", "consolidated*"],
                      local_files_only=constants.HF_HUB_OFFLINE)


def train():
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    if JOB["device"] == "cuda":
        os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")  # one card, also when there are several
    elif JOB["device"] == "cpu":
        os.environ["CUDA_VISIBLE_DEVICES"] = ""  # LlamaFactory takes a card whenever it sees one
    from llamafactory.extras import packages  # noqa: F401  isort: skip  before TRL is loaded, which otherwise takes missing packages for installed ones
    import torch
    import yaml
    from llamafactory.model import loader
    from llamafactory.train.tuner import run_exp
    from transformers.integrations import TrackioCallback

    read, dtype = loader.load_config, getattr(torch, JOB["dtype"])

    def config(model_args):
        """LlamaFactory loads a model in the precision that the model's own file names, and has no setting for it. The job says it here."""
        found = read(model_args)
        found.dtype = model_args.compute_dtype = dtype
        return found

    class Numbers(TrackioCallback):
        """LlamaFactory measures once more when the training is over. Trackio has closed its file by then, and stops with an error."""

        over = False

        def on_train_begin(self, args, state, control, model=None, **more):
            if dtype not in {p.dtype for p in model.parameters() if not p.requires_grad}:
                sys.exit(f"LlamaFactory did not load the model in {JOB['dtype']}.")
            super().on_train_begin(args, state, control, model=model, **more)

        def on_train_end(self, *args, **more):
            super().on_train_end(*args, **more)
            self.over = True

        def on_log(self, *args, **more):
            if not self.over:
                super().on_log(*args, **more)

    loader.load_config = config
    run_exp(yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8")), callbacks=[Numbers()])


if __name__ == "__main__":
    steps = dict(before=before, train=train)
    if len(sys.argv) != 2 or sys.argv[1] not in steps:
        sys.exit(__doc__)
    steps[sys.argv[1]]()
