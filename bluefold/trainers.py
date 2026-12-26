"""LlamaFactory, ms-swift and Unsloth, next to the training tools of the engine.

They train with PyTorch and PEFT, as TRL does, so their runs are answered, judged and merged in the same way. Only the training
is their own. A job of theirs has one file more, train.py, with the steps `before` and `train`.

None of them uses its own idea of a chat template. `before` makes the tokens of every row with the functions in answer.py that
also make the tokens of a question. So the model sees the same text in training as when it answers.
"""

from pathlib import Path

HERE = Path(__file__).parent
COMMAND = '"$ENV/bin/python" train.py before && "$ENV/bin/python" train.py train'


# Every name below is a field of one of these files:
#   https://github.com/hiyouga/LlamaFactory/tree/v0.9.5/src/llamafactory/hparams
#   https://github.com/huggingface/transformers/blob/v5.6.0/src/transformers/training_args.py
def llamafactory_config(o):
    config = dict(
        model_name_or_path=o["model"],
        model_revision=o["revision"],
        stage=o["method"],
        do_train=True,
        finetuning_type="lora",
        lora_target="all",
        lora_rank=o["loraR"],
        lora_alpha=o["loraAlpha"],
        lora_dropout=0.0,
        # train.py has made the tokens already. LlamaFactory still wants the names of two data sets and of a template, and uses none.
        tokenized_path="out/cache/tokens",
        dataset="train",
        eval_dataset="validation",
        template="empty",
        cutoff_len=o["maxLength"],
        output_dir="out",
        max_steps=o["maxSteps"],
        per_device_train_batch_size=o["batch"],
        per_device_eval_batch_size=o["batch"],
        gradient_accumulation_steps=1,
        learning_rate=o["learningRate"],
        lr_scheduler_type="linear",
        warmup_steps=0,
        optim="adamw_torch",
        weight_decay=0.0,
        max_grad_norm=1.0,
        seed=o["seed"],
        bf16=o["device"] == "cuda",
        disable_gradient_checkpointing=not o["checkpointing"],
        eval_strategy="steps",
        eval_steps=o["evalEvery"],
        eval_on_start=True,
        logging_strategy="steps",
        logging_steps=1,
        logging_nan_inf_filter=False,
        include_num_input_tokens_seen=True,
        save_strategy="no",
        # train.py writes the numbers down with Trackio, under this name.
        report_to="none",
        project="bluefold",
        run_name="run",
        push_to_hub=False,
    )
    if o["method"] == "dpo":
        config.update(pref_beta=0.1, pref_loss="sigmoid", dpo_label_smoothing=0.0)
    return config


# https://github.com/modelscope/ms-swift/tree/v4.6.2/swift/arguments
def swift_config(o):
    config = dict(
        # train.py puts the model and the rows there, and knows the template.
        model=f"out/cache/{o['model'].split('/')[-1]}",
        check_model=False,
        template="bluefold",
        dataset=["out/cache/train.jsonl"],
        val_dataset=["out/cache/validation.jsonl"],
        split_dataset_ratio=0.0,
        dataset_shuffle=False,
        dataset_num_proc=None,  # with 1 there would already be a second process
        load_from_cache_file=False,
        strict=True,
        max_length=o["maxLength"],
        truncation_strategy="delete",
        torch_dtype=o["dtype"],
        bf16=o["device"] == "cuda",
        fp16=False,
        tuner_type="lora",
        lora_rank=o["loraR"],
        lora_alpha=o["loraAlpha"],
        lora_dropout=0.0,
        target_modules=["all-linear"],
        output_dir="out",
        add_version=False,
        max_steps=o["maxSteps"],
        per_device_train_batch_size=o["batch"],
        per_device_eval_batch_size=o["batch"],
        gradient_accumulation_steps=1,
        gradient_checkpointing=o["checkpointing"],
        learning_rate=o["learningRate"],
        lr_scheduler_type="linear",
        warmup_steps=0,
        optim="adamw_torch",
        adam_beta2=0.999,
        weight_decay=0.0,
        max_grad_norm=1.0,
        seed=o["seed"],
        eval_strategy="steps",
        eval_steps=o["evalEvery"],
        eval_on_start=True,
        logging_strategy="steps",
        logging_steps=1,
        logging_nan_inf_filter=False,
        include_num_input_tokens_seen=True,
        save_strategy="no",
        dataloader_num_workers=0,
        report_to=["trackio"],
        project="bluefold",
        run_name="run",
        push_to_hub=False,
    )
    if o["method"] == "dpo":
        config.update(rlhf_type="dpo", beta=0.1, loss_type=["sigmoid"])
    return config


# The arguments of the three calls in train.py:
#   https://github.com/unslothai/unsloth/blob/2026.12.15/unsloth/models/loader.py (from_pretrained)
#   https://github.com/unslothai/unsloth/blob/2026.12.15/unsloth/models/llama.py (get_peft_model)
#   https://github.com/huggingface/trl/blob/v1.20.0/trl/trainer/sft_config.py
def unsloth_config(o):
    return dict(
        # Without the exact name Unsloth may take a changed copy of the model, from its own account on Hugging Face.
        model=dict(model_name=o["model"], revision=o["revision"], use_exact_model_name=True, max_seq_length=o["maxLength"], dtype=o["dtype"], load_in_4bit=False),
        lora=dict(
            r=o["loraR"],
            target_modules="all-linear",
            lora_alpha=o["loraAlpha"],
            lora_dropout=0.0,
            use_gradient_checkpointing="unsloth" if o["checkpointing"] else False,
            random_state=o["seed"],
        ),
        training=dict(
            output_dir="out",
            dataset_kwargs=dict(skip_prepare_dataset=True),  # train.py has made the tokens already
            max_steps=o["maxSteps"],
            per_device_train_batch_size=o["batch"],
            per_device_eval_batch_size=o["batch"],
            gradient_accumulation_steps=1,
            learning_rate=o["learningRate"],
            lr_scheduler_type="linear",
            warmup_steps=0,
            optim="adamw_torch",
            weight_decay=0.0,
            max_grad_norm=1.0,
            max_length=o["maxLength"],
            seed=o["seed"],
            bf16=o["device"] == "cuda",
            packing=False,
            loss_type="nll",
            eval_strategy="steps",
            eval_steps=o["evalEvery"],
            eval_on_start=True,
            logging_strategy="steps",
            logging_steps=1,
            logging_nan_inf_filter=False,
            include_num_input_tokens_seen=True,
            save_strategy="no",
            report_to="trackio",
            project="bluefold",
            run_name="run",
            push_to_hub=False,
        ),
    )


def add(tools, adapters):
    """Called by the engine with its own lists, see the end of engine/tools.py."""
    runs = tools["trl"]["label"]
    like_trl = dict(rows=adapters["trl"]["rows"], adapter=adapters["trl"]["adapter"], engine=adapters["trl"]["engine"])

    def ours(id, name, **more):
        return dict(like_trl, command=COMMAND, marker="train.py train", train=HERE / f"templates/train_{name}.py", lock=HERE / f"locks/{id}.lock", **more)

    tools["llamafactory"].update(
        label=runs, methods=["sft", "dpo"], macos=14, linux=True,
        # A Mac: 1.4 GB once installed, and room for the downloads. Linux: 3.5 GB to download, unpacked about three times that.
        space=dict(Darwin=2_200_000_000, Linux=14_000_000_000), hardware="made for NVIDIA, AMD and Ascend cards, and runs on Apple silicon too",
    )
    adapters["llamafactory"] = ours("llamafactory", "llamafactory", config=llamafactory_config)
    tools["ms-swift"].update(
        label=runs, methods=["sft", "dpo"], macos=14, linux=True,
        source=["crcmod", "oss2", "transformers-stream-generator"],  # a kit holds ready-made packages only, see kit.py
        space=dict(Darwin=2_200_000_000, Linux=13_500_000_000), hardware="made for NVIDIA, AMD and Ascend cards, and runs on Apple silicon too",
    )
    adapters["ms-swift"] = ours("ms-swift", "swift", config=swift_config)
    tools["unsloth"].update(
        label=tools["axolotl"]["label"], methods=["sft"], linux=True, space=dict(Linux=13_000_000_000),
        hardware="made for NVIDIA, AMD and Intel cards, and trains with other code on a Mac",
    )
    adapters["unsloth"] = ours("unsloth", "unsloth", config=unsloth_config)
