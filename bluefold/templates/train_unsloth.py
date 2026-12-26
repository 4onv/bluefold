"""The training of this run, with Unsloth.

python train.py before    makes the tokens of every row, and gets the base model if this computer may go online
python train.py train     trains as config.yaml says, without internet

Unsloth has no file for its settings. The three parts of config.yaml are the arguments of the three calls below.
"""

import json
import os
import sys
from pathlib import Path

JOB = json.loads(Path("job.json").read_text(encoding="utf-8"))
CACHE = Path("out/cache")


def before():
    from answer import rows, shown, tokenizer, trained, whole
    from datasets import Dataset, DatasetDict
    from huggingface_hub import constants, snapshot_download

    base, tok = JOB["base"], tokenizer()

    def tokens(row):
        question, (said,) = trained(row)
        start, ids = len(shown(tok, question)), whole(tok, question + said)
        return dict(input_ids=ids, attention_mask=[1] * len(ids), labels=[-100] * start + ids[start:])

    DatasetDict({part: Dataset.from_list([tokens(row) for row in rows(f"data/{part}.jsonl")]) for part in ("train", "validation")}).save_to_disk(str(CACHE / "tokens"))
    snapshot_download(base["model"], revision=base["revision"], allow_patterns=["*.json", "*.safetensors", "*.jinja", "*.txt", "*.model"], ignore_patterns=["*/*", "consolidated*"],
                      local_files_only=constants.HF_HUB_OFFLINE)


def train():
    # Without the third one Unsloth downloads a small file at every start, to count how often it is used.
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", UNSLOTH_DISABLE_STATISTICS="1", UNSLOTH_COMPILE_LOCATION=str(CACHE / "unsloth"))
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "0")  # one card, also when there are several
    from unsloth import FastLanguageModel  # isort: skip  before the others, because it changes them
    import torch
    import yaml
    from datasets import load_from_disk
    from transformers import DataCollatorForSeq2Seq
    from trl import SFTConfig, SFTTrainer

    config = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
    model, tok = FastLanguageModel.from_pretrained(**config["model"])
    if getattr(torch, JOB["dtype"]) not in {p.dtype for p in model.parameters()}:
        sys.exit(f"Unsloth did not load the model in {JOB['dtype']}.")
    model = FastLanguageModel.get_peft_model(model, **config["lora"])
    rows = load_from_disk(str(CACHE / "tokens"))
    trainer = SFTTrainer(model=model, args=SFTConfig(**config["training"]), train_dataset=rows["train"], eval_dataset=rows["validation"], processing_class=tok,
                         data_collator=DataCollatorForSeq2Seq(getattr(tok, "tokenizer", tok)))
    trainer.train()
    trainer.save_model("out")


if __name__ == "__main__":
    steps = dict(before=before, train=train)
    if len(sys.argv) != 2 or sys.argv[1] not in steps:
        sys.exit(__doc__)
    steps[sys.argv[1]]()
