"""Where TRL trains on this computer, in which precision, and how much memory that takes at least."""

import platform
import shutil

# The largest model we trained on the graphics chip has 596 million parameters. A little room, for the same size counted differently.
TRIED = 650_000_000


def usual():
    if shutil.which("nvidia-smi"):
        return "cuda"
    return "metal" if platform.system() == "Darwin" and platform.machine() == "arm64" else "cpu"


def precision(device, parameters):
    """(dtype, activation checkpointing). The one rule for training, answering and the memory a model needs."""
    if device == "cpu" or device == "metal" and parameters is not None and parameters <= TRIED:
        return "float32", False
    return "bfloat16", True


def memory(parameters, device=None):
    """Bytes that training with TRL holds at least: the model, and what a small batch of short rows adds.

    A line through what the chip of an M4 Pro held at most, with SFT and four short rows per step. In float32: 2.5 GB for 135
    million parameters and 4.5 GB for 596 million. In bfloat16 with checkpointing: 1.25 and 2.5 GB.
    More or longer rows, and preference pairs, take more. Nothing larger was measured.
    """
    dtype, _ = precision(device or usual(), parameters)
    return round(parameters * 4.4 + 1.9e9 if dtype == "float32" else parameters * 2.7 + 0.9e9)
