"""Recipes are untrusted hints. No user project, model or trainer is needed."""

import json
import os

import pytest

from bluefold import training_discovery as discovery
from bluefold.training_discovery import inspect_recipe

PRIVATE = "private-name-that-must-never-be-returned"


@pytest.mark.parametrize("method", ["SFT", "DPO", "ORPO", "GRPO", "PPO", "KTO"])
def test_trl_script_reads_only_fixed_evidence_and_literal_numbers(tmp_path, method):
    source = tmp_path / f"{PRIVATE}.py"
    source.write_text(f"""
from pathlib import Path
from trl import {method}Trainer as Trainer
import trl as lib
from peft import LoraConfig
Path(__file__).with_name('unexpected').touch()
config = lib.{method}Config(output_dir='{PRIVATE}', learning_rate=2e-5, per_device_train_batch_size=2,
                            num_train_epochs=1.5, max_steps=get_steps(), max_length=4096)
trainer = Trainer(model='{PRIVATE}', args=config, peft_config=LoraConfig(r=4, lora_alpha=16))
""")
    before = source.read_bytes()
    info = inspect_recipe(source)
    assert info == dict(
        framework="TRL",
        method=method,
        tuning="LoRA",
        settings=dict(
            learningRate=2e-5,
            batch=2,
            epochs=1.5,
            maxLength=4096,
            loraR=4,
            loraAlpha=16,
        ),
        signals=["Adapter configuration", "Trainer call", "Training arguments"],
        notes=[],
    )
    assert PRIVATE not in json.dumps(info)
    assert source.read_bytes() == before and not (tmp_path / "unexpected").exists()


def test_llamafactory_yaml_near_log(tmp_path):
    log = tmp_path / "trainer_log.jsonl"
    log.write_text('{"step": 13, "loss": 0.23}')
    (tmp_path / "train.yaml").write_text(
        f"stage: dpo\nfinetuning_type: lora\nmodel_name_or_path: {PRIVATE}\ndataset: {PRIVATE}\n"
        "lora_rank: 8\nlearning_rate: 5e-6\nper_device_train_batch_size: 4\nmax_steps: 120\n"
        "eval_steps: 10\ncutoff_len: 2048\n"
    )
    info = inspect_recipe(log, tmp_path.name)
    assert info == inspect_recipe(tmp_path, tmp_path.name)
    assert (info["framework"], info["method"], info["tuning"]) == (
        "LlamaFactory",
        "DPO",
        "LoRA",
    )
    assert info["settings"] == dict(
        learningRate=5e-6, batch=4, maxSteps=120, loraR=8, evalEvery=10, maxLength=2048
    )
    assert PRIVATE not in json.dumps(info)


def test_relative_runs_are_isolated_and_direct_selection_does_not_mix(tmp_path):
    (tmp_path / "config.yml").write_text("stage: ppo")
    folder = tmp_path / "experiments" / "first"
    folder.mkdir(parents=True)
    (folder / "config.yml").write_text(
        "base_model: private\nrl: orpo\nadapter: qlora\nmicro_batch_size: 3\nsequence_len: 512"
    )
    second = folder.parent / "second"
    second.mkdir()
    (second / "train.py").write_text("from trl import SFTTrainer\nSFTTrainer()")
    info = inspect_recipe(tmp_path, "experiments/first")
    assert (info["framework"], info["method"], info["tuning"]) == (
        "Axolotl",
        "ORPO",
        "QLoRA",
    )
    assert info["settings"] == dict(batch=3, maxLength=512)
    assert inspect_recipe(tmp_path, "experiments/second")["method"] == "SFT"
    assert not inspect_recipe(tmp_path, "experiments/third")["method"]
    (second / "config.yml").write_text("stage: dpo\nlearning_rate: 2e-5")
    conflict = inspect_recipe(second)
    assert conflict["method"] is None and not conflict["settings"] and conflict["notes"]
    assert inspect_recipe(second / "train.py")["method"] == "SFT"


def test_transformers_and_adapter_json_ignore_model_files_and_data(
    tmp_path, monkeypatch
):
    (tmp_path / "training_args.json").write_text(
        json.dumps(
            dict(
                learning_rate=1e-4,
                per_device_train_batch_size=2,
                eval_steps=0.1,
                max_steps=-1,
                num_train_epochs=2,
                run_name=PRIVATE,
                output_dir=PRIVATE,
                hub_token=PRIVATE,
            )
        )
    )
    (tmp_path / "adapter_config.json").write_text(
        '{"peft_type": "LORA", "r": 8, "lora_alpha": 32}'
    )
    (tmp_path / "trainer_state.json").write_text(
        '{"global_step": 10, "max_steps": 30, "log_history": []}'
    )
    for file in (
        ".env",
        "training_args.bin",
        "train.json",
        "dataset.jsonl",
        "model.safetensors",
        "adapter_model.bin",
    ):
        (tmp_path / file).write_text(PRIVATE)
    original = discovery._snapshot

    def read(root, parts, info):
        assert parts[-1] in {
            "adapter_config.json",
            "training_args.json",
            "trainer_state.json",
        }
        return original(root, parts, info)

    monkeypatch.setattr(discovery, "_snapshot", read)
    info = inspect_recipe(tmp_path)
    assert (
        info["framework"] == "Transformers"
        and not info["method"]
        and info["tuning"] == "LoRA"
    )
    assert info["settings"] == dict(
        learningRate=1e-4, batch=2, loraR=8, loraAlpha=32, epochs=2, maxSteps=30
    )
    assert PRIVATE not in json.dumps(info)


def test_conflicting_settings_and_unsafe_numbers(tmp_path):
    (tmp_path / "args.json").write_text(
        '{"rlhf_type":"GRPO","tuner_type":"lora","learning_rate":0.1,"max_steps":50}'
    )
    (tmp_path / "config.yaml").write_text(
        "learning_rate: 0.2\nlora_rank: 1.5\nnum_train_epochs: nan\nper_device_train_batch_size: true\n"
        "lora_alpha: 1e999\nmax_length: -1\n"
    )
    info = inspect_recipe(tmp_path)
    assert (info["framework"], info["method"], info["tuning"]) == (
        "ms-swift",
        "GRPO",
        "LoRA",
    )
    assert info["settings"] == dict(maxSteps=50) and info["notes"]
    json.dumps(info, allow_nan=False)


@pytest.mark.parametrize(
    "bad",
    [
        'stage: !!python/object/apply:os.system ["touch unexpected"]',
        "key: &alias [dpo]\nstage: *alias",
        "stage: dpo\nstage: ppo",
        "[" * 3000 + "] " * 3000,
    ],
)
def test_bad_yaml_returns_fixed_note(tmp_path, bad, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "config.yaml").write_text(bad)
    info = inspect_recipe(tmp_path)
    assert not (tmp_path / "unexpected").exists()
    assert (
        not info["method"]
        and not info["settings"]
        and info["notes"] == [discovery._INCOMPLETE]
    )


def test_scan_caps_and_invalid_scope(tmp_path, monkeypatch):
    (tmp_path / "train.py").write_text("from trl import SFTTrainer\nSFTTrainer()")
    (tmp_path / "config.yml").write_text("stage: dpo\n#" + "a" * discovery._MAX_FILE)
    info = inspect_recipe(tmp_path)
    assert info["method"] == "SFT" and info["notes"]
    for run in ("../other", "..", "/tmp", "path\\nested", "C:/temp", ".env", "", []):
        assert not inspect_recipe(tmp_path, run)["method"]
    monkeypatch.setattr(discovery, "_MAX_TOTAL", 6)
    assert not inspect_recipe(tmp_path)["method"]


@pytest.mark.skipif(os.name == "nt", reason="POSIX links and pipes")
def test_linked_files_and_subdirectories_do_not_escape(tmp_path):
    root, sibling = tmp_path / "logs", tmp_path / "another"
    root.mkdir()
    sibling.mkdir()
    outside = sibling / "train.py"
    outside.write_text("from trl import DPOTrainer\nDPOTrainer()")
    (root / "train.py").symlink_to(outside)
    (root / "linked").symlink_to(sibling, target_is_directory=True)
    os.link(outside, root / "train_copy.py")
    os.mkfifo(root / "config.yml")
    assert not inspect_recipe(root)["method"]
    assert not inspect_recipe(root, "linked")["method"]
    assert not inspect_recipe(root / "train.py")["method"]


def test_model_metadata_is_not_a_training_recipe(tmp_path):
    (tmp_path / "config.json").write_text(
        '{"architectures": ["Example"], "model_type": "example", "max_length": 16}'
    )
    report = inspect_recipe(tmp_path)
    assert not report["settings"] and not report["signals"]


def test_direct_recipe_with_adapter_metadata(tmp_path):
    (tmp_path / "adapter_config.json").write_text('{"peft_type": "LORA", "r": 8}')
    (tmp_path / "sample_lora_dpo.yaml").write_text(
        "framework: trl\nmethod: dpo\nadapter: qlora\nseed: 0\n"
    )
    report = inspect_recipe(tmp_path)
    assert report["framework"] == "TRL" and report["method"] == "DPO"
    assert report["tuning"] == "QLoRA" and report["settings"] == dict(loraR=8, seed=0)
    assert not report["notes"]
