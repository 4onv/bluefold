"""The catalog is a static hardware reference, never a live measurement."""

import json
from urllib.parse import urlsplit

import pytest

from bluefold import gpu_catalog


@pytest.mark.parametrize("driver_name, profile_id, target, units, cores, matrix, capacity, memory, bandwidth, power", [
    ("NVIDIA H100 80GB HBM3", "h100-sxm-80gb", "sm_90", 132, 16896, 528, 80, "HBM3", 3350, 700),
    ("NVIDIA H100 PCIe", "h100-pcie-80gb", "sm_90", 114, 14592, 456, 80, "HBM2e", 2000, 350),
    ("NVIDIA A100-SXM4-80GB", "a100-sxm-80gb", "sm_80", 108, 6912, 432, 80, "HBM2e", 2039, 400),
    ("NVIDIA A100 80GB PCIe", "a100-pcie-80gb", "sm_80", 108, 6912, 432, 80, "HBM2e", 1935, 300),
    ("NVIDIA GeForce RTX 4090", "rtx-4090", "sm_89", 128, 16384, 512, 24, "GDDR6X", 1008, 450),
    ("NVIDIA H200 SXM", "h200-sxm-141gb", "sm_90", 132, 16896, 528, 141, "HBM3e", 4800, 700),
])
def test_driver_names_select_the_specific_board(driver_name, profile_id, target, units, cores, matrix, capacity,
                                                memory, bandwidth, power):
    profile = gpu_catalog.identify(driver_name)
    assert profile["id"] == "nvidia-" + profile_id
    assert (profile["vendor"], profile["computeTarget"], profile["unit"]) == ("NVIDIA", target, "SM")
    assert (profile["units"], profile["cores"], profile["matrixUnits"]) == (units, cores, matrix)
    assert (profile["memoryGB"], profile["memoryType"], profile["bandwidthGBs"]) == (capacity, memory, bandwidth)
    assert profile["powerW"] == power
    assert profile == gpu_catalog.identify("  " + driver_name.lower().replace(" ", "  "))


@pytest.mark.parametrize("name", [
    None, {}, [], 0, True, "", "NVIDIA H100", "H100 NVL", "NVIDIA H100 NVL", "NVIDIA H100 80GB",
    "NVIDIA A100", "NVIDIA A100 80GB", "NVIDIA A100-SXM4-40GB", "NVIDIA H200", "NVIDIA H200 NVL",
    "NVIDIA H200 141GB HBM3e", "NVIDIA H800 PCIe", "NVIDIA GeForce RTX 4090 Laptop GPU",
    "NVIDIA GeForce RTX 4090 D", "NVIDIA A100-SXM4-80GB MIG 1g.10gb", "MIG NVIDIA H100 80GB HBM3",
    "NVIDIA H100 80GB HBM3 MIG 7g.80gb", "NVIDIA H100-80C", "GPU 0: NVIDIA H100 PCIe",
    "NVIDIA H100 PCIe\n", "NVIDIA GeForce RTX 4090\x00", "NVIDIA H100 PCIe" + " " * 129,
])
def test_unknown_ambiguous_partitioned_and_untrusted_names_are_not_guessed(name):
    assert gpu_catalog.identify(name) is None


def test_names_are_unambiguous_and_sources_belong_to_the_vendor():
    profiles = gpu_catalog.list_profiles()
    assert json.loads(json.dumps(profiles, allow_nan=False)) == profiles
    assert len({profile["id"] for profile in profiles}) == len(profiles)
    for profile in profiles:
        assert profile.keys() == profiles[0].keys()
        assert profile["sources"]
        for source in profile["sources"]:
            url = urlsplit(source)
            assert url.scheme == "https" and url.hostname.endswith(".nvidia.com")
        for name in (profile["name"], *profile["aliases"]):
            assert gpu_catalog.identify(name) == profile
        assert profile["matrixName"] == "Tensor Cores" and profile["registers"] == 65536
        assert (profile["sharedKB"], profile["warps"], profile["l2MB"]) == {
            "Hopper": (228, 64, 50), "Ampere": (164, 64, 40), "Ada Lovelace": (100, 48, 72)
        }[profile["architecture"]]
    assert gpu_catalog.identify("NVIDIA H200 SXM")["busBits"] is None
    assert gpu_catalog.identify("NVIDIA H100 PCIe")["busBits"] == 5120
    assert gpu_catalog.identify("NVIDIA GeForce RTX 4090")["busBits"] == 384


def test_profile_edits_cannot_change_the_catalog_or_cross_boards():
    original = gpu_catalog.list_profiles()
    changed = gpu_catalog.list_profiles()
    for profile in changed:
        profile["sources"].clear()
        profile["name"] = "other"
        gpu_catalog.identify(profile["aliases"][0])["aliases"].clear()
    assert gpu_catalog.list_profiles() == original
