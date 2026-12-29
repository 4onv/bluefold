"""Provider boundary for architecture references and already approved device telemetry."""

from typing import Literal, Protocol

from . import gpu_catalog, inference_devices
from .engine.api import call

Status = Literal["matched", "unknown", "partition", "capacity"]


class Provider(Protocol):
    """Drivers retain native counter semantics. Reference limits describe a full board."""

    name: str
    query: str

    def inventory(self, target: dict) -> dict: ...
    def overlay(self, snapshot: dict, exporter: str | None) -> dict: ...
    def profiles(self) -> list[dict]: ...
    def identify(self, device: dict) -> tuple[Status, dict | None]: ...


class Nvidia:
    name = "NVIDIA"
    query = inference_devices.QUERY
    topology_query = inference_devices.TOPOLOGY_QUERY

    def topology(self, target):
        return inference_devices.read_topology(target)

    def inventory(self, target):
        return inference_devices.read_devices(target)

    def overlay(self, snapshot, exporter):
        return inference_devices.profile(snapshot, exporter)

    def profiles(self):
        return gpu_catalog.list_profiles()

    def identify(self, device):
        """Never infer a board variant from capacity alone or apply full limits to a known slice."""
        name = device["name"]
        if device.get("partition") or "MIG" in name.upper().split():
            return "partition", None
        profile = gpu_catalog.identify(name)
        if not profile:
            return "unknown", None
        # Allow memory reserved by firmware or ECC, but reject major discrepancies.
        capacity = device.get("totalMemoryMiB")
        nominal = profile["memoryGB"] * 1024
        if capacity is None or not .90 * nominal <= capacity <= 1.05 * nominal:
            return "capacity", None
        return "matched", profile


NVIDIA = Nvidia()
PROVIDERS: tuple[Provider, ...] = (NVIDIA,)


def _published(profile):
    return {k: v for k, v in profile.items() if k != "aliases"}


@call
def gpu_architectures():
    """Browse published board profiles offline, without touching a device or server."""
    return [_published(row) for provider in PROVIDERS for row in provider.profiles()]


def describe(provider: Provider, device):
    """Providers own board matching, memory units and partition semantics."""
    status, profile = provider.identify(device)
    visible = _published(profile) if status == "matched" and profile else None
    return dict(provider=provider.name, status=status, profile=visible)


def overlay(provider: Provider, snapshot, exporter):
    result = provider.overlay(snapshot, exporter)
    devices = [dict(d, architecture=describe(provider, d)) for d in result["devices"]]
    return dict(result, devices=devices)
