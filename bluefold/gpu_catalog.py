"""Published full-device specifications for the hardware view.

These are reference limits, independent of live readings and worker topology.
Memory bandwidth is in decimal GB/s. Shared memory, 32-bit register count and
resident warps are maxima per compute unit. Power is the reference board's
TDP (TGP for GeForce), which can differ from the configured power limit.
"""

from copy import deepcopy

_HOPPER = "https://developer.nvidia.com/blog/nvidia-hopper-architecture-in-depth/"
_CUDA = "https://developer.nvidia.com/cuda/gpus"
_H100_PCIE = "https://www.nvidia.com/content/dam/en-zz/Solutions/gtcs22/data-center/h100/PB-11133-001_v01.pdf"
_H200 = "https://developer-blogs.nvidia.com/wp-content/uploads/2024/08/CUDA-Programming-and-Optimization.pdf"
_ADA = "https://images.nvidia.com/aem-dam/Solutions/geforce/ada/nvidia-ada-gpu-architecture.pdf"

# Keep the compute unit and matrix engine labels with the vendor. In
# particular, a CUDA SM count is not interchangeable with a CU count.
_NVIDIA = dict(vendor="NVIDIA", unit="SM", matrixName="Tensor Cores", registers=65536)
_GH100 = dict(**_NVIDIA, architecture="Hopper", computeTarget="sm_90", sharedKB=228,
              warps=64, l2MB=50, pcie="Gen 5")
_GA100 = dict(**_NVIDIA, architecture="Ampere", computeTarget="sm_80", sharedKB=164,
              warps=64, l2MB=40, pcie="Gen 4", units=108, cores=6912, matrixUnits=432,
              memoryGB=80, memoryType="HBM2e", busBits=5120, link="NVLink · 600 GB/s",
              sources=["https://www.nvidia.com/en-gb/data-center/a100/", _HOPPER,
                       "https://docs.nvidia.com/cuda/ampere-tuning-guide/", _CUDA])

# Use shipping product specifications for bandwidth and power, and the
# architecture tables for the enabled hardware (not the full, uncut die).
_PROFILES = [
    dict(**_GH100, id="nvidia-h100-sxm-80gb", name="NVIDIA H100 SXM 80 GB",
         units=132, cores=16896, matrixUnits=528, memoryGB=80, memoryType="HBM3",
         busBits=5120, bandwidthGBs=3350, powerW=700, link="NVLink · 900 GB/s",
         aliases=["NVIDIA H100 80GB HBM3", "NVIDIA H100 SXM 80GB", "NVIDIA H100 80GB SXM",
                  "NVIDIA H100-SXM5-80GB", "NVIDIA H100 SXM5 80GB"],
         sources=["https://www.nvidia.com/en-us/data-center/h100/", _HOPPER,
                  "https://docs.nvidia.com/cuda/hopper-tuning-guide/", _CUDA]),
    dict(**_GH100, id="nvidia-h100-pcie-80gb", name="NVIDIA H100 PCIe 80 GB",
         units=114, cores=14592, matrixUnits=456, memoryGB=80, memoryType="HBM2e",
         busBits=5120, bandwidthGBs=2000, powerW=350, link="NVLink · 600 GB/s",
         aliases=["NVIDIA H100 PCIe", "NVIDIA H100 PCIe 80GB", "NVIDIA H100 80GB PCIe",
                  "NVIDIA H100-PCIE-80GB", "NVIDIA H100 80GB HBM2e"],
         sources=[_H100_PCIE, _HOPPER, "https://docs.nvidia.com/cuda/hopper-tuning-guide/", _CUDA]),
    dict(**_GA100, id="nvidia-a100-sxm-80gb", name="NVIDIA A100 SXM 80 GB",
         bandwidthGBs=2039, powerW=400,
         aliases=["NVIDIA A100-SXM4-80GB", "NVIDIA A100 SXM4 80GB", "NVIDIA A100 SXM 80GB",
                  "NVIDIA A100 80GB SXM", "NVIDIA A100 80GB SXM4"]),
    dict(**_GA100, id="nvidia-a100-pcie-80gb", name="NVIDIA A100 PCIe 80 GB",
         bandwidthGBs=1935, powerW=300,
         aliases=["NVIDIA A100 80GB PCIe", "NVIDIA A100-PCIE-80GB", "NVIDIA A100 PCIe 80GB"]),
    dict(**_NVIDIA, id="nvidia-rtx-4090", name="NVIDIA GeForce RTX 4090",
         architecture="Ada Lovelace", computeTarget="sm_89", sharedKB=100, warps=48,
         l2MB=72, pcie="Gen 4", units=128, cores=16384, matrixUnits=512,
         memoryGB=24, memoryType="GDDR6X", busBits=384, bandwidthGBs=1008,
         powerW=450, link="No NVLink", aliases=["GeForce RTX 4090"],
         sources=["https://www.nvidia.com/en-us/geforce/graphics-cards/40-series/rtx-4090/",
                  _ADA, "https://docs.nvidia.com/cuda/ada-tuning-guide/", _CUDA]),
    # H200 SXM slides 4–5 give the SM count and resources per SM. Bus
    # width is not specified there. Do not infer it from memory capacity.
    dict(**_GH100, id="nvidia-h200-sxm-141gb", name="NVIDIA H200 SXM 141 GB",
         units=132, cores=16896, matrixUnits=528, memoryGB=141, memoryType="HBM3e",
         busBits=None, bandwidthGBs=4800, powerW=700, link="NVLink · 900 GB/s",
         aliases=["NVIDIA H200 SXM", "NVIDIA H200 SXM 141GB", "NVIDIA H200 141GB SXM",
                  "NVIDIA H200-SXM5-141GB", "NVIDIA H200 SXM5 141GB"],
         sources=["https://www.nvidia.com/en-us/data-center/h200/", _H200,
                  "https://docs.nvidia.com/cuda/hopper-tuning-guide/", _CUDA]),
]

_NAMES = {name.lower(): profile for profile in _PROFILES for name in [profile["name"], *profile["aliases"]]}


def list_profiles():
    """Return independent JSON-ready records in display order."""
    return [deepcopy(profile) for profile in _PROFILES]


def identify(name):
    """Match only a complete known board name, never a substring or memory size.

    A parent GPU name alone cannot identify a workload's partition. Callers
    with separate MIG or virtual-device evidence must exclude those devices.
    """
    if not isinstance(name, str) or len(name) > 128 or not name.isascii() or not name.isprintable():
        return None
    return deepcopy(_NAMES.get(" ".join(name.lower().split())))
