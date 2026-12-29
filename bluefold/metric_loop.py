"""Local metric relationships and the exact, optional evidence a person can share with their agent."""

from collections import defaultdict

from . import benchmark_gpu, gpu_diagnosis, metric_advisor, metric_relations
from .engine import Problem
from .engine.files import digest


def _track(key, label, unit, points):
    return dict(key=key, label=label, unit=unit, points=[list(p) for p in points[-120:]])


def training(validated):
    # Match before downsampling. A validation run might log once every hundred optimizer steps.
    values, tracks, ambiguous = {}, {}, set()
    for raw, phase, name, (_, label, unit), points in validated:
        key = f"{phase}/{name}"
        if key in values:
            ambiguous.add(key)
        values[key] = points
        prefix = "Training" if phase == "train" else "Validation"
        tracks[raw] = None if raw in tracks else _track(raw, f"{prefix} · {label}", unit, points)
    for key in ambiguous:
        del values[key]
    return dict(findings=metric_relations.analyze("training", values), tracks=[t for t in tracks.values() if t],
                ambiguous=len(ambiguous), packet=None, device=None)


def attach_packet(analysis, domain, identity, hardware=None):
    if packet := metric_advisor.packet(domain, analysis["findings"], hardware=hardware):
        # Keep identifiers out of the message, but bind consent to a specific source and observation window.
        analysis["packet"] = dict(packet, stamp=digest([identity, packet["stamp"], analysis["findings"]]))


def observe(session, sample, device, previous_source, session_id):
    """Hold only numeric readings for the current model incarnation. Never pool across GPUs."""
    engine = sample["engine"]
    state = session.previous or {}
    source = state.get("source")
    at = sample["at"]
    history = session.history
    devices = (sample.get("host") or {}).get("devices", [])
    settings = (engine or {}).get("settings") or {}
    inventory = digest([sorted((d["architecture"]["provider"], d["uuid"], d["name"], d.get("driver"), d.get("totalMemoryMiB"),
                                d["architecture"]["status"]) for d in devices if d.get("architecture")),
                        settings.get("tensorParallel"), settings.get("pipelineParallel")])
    changed = session.hardware is not None and session.hardware != inventory
    session.hardware = inventory
    reset = bool(history) and (changed or previous_source != source or state.get("counterReset", False)
                               or not 0 < at - history[-1][0] <= 75_000)
    if reset:
        history.clear()
        session.packets.clear()
        device = None
    selected = next((d for d in devices if d["uuid"] == device), None) if device else next(iter(devices), None)
    known = metric_relations.INFERENCE

    def fields(data):
        return {k: v for k, v in data.items() if k in known and v is not None}

    history.append((at, fields(engine["metrics"]) if engine else {}, {d["uuid"]: fields(d) for d in devices}))
    uuid = selected["uuid"] if selected else None
    values = defaultdict(list)
    for x, engine_values, gpu_values in history:
        for k, v in (engine_values | gpu_values.get(uuid, {})).items():
            values[k].append([x, v])
    findings = metric_relations.analyze("inference", values)
    tracks = [_track(key, *info, values[key]) for key, info in known.items() if key in values]
    analysis = dict(findings=findings, tracks=tracks, ambiguous=0, packet=None, device=uuid, reset=reset)
    hardware = None
    if selected and selected.get("architecture"):
        board = selected["architecture"]
        distributed = any((settings.get(k) or 1) != 1 for k in ("tensorParallel", "pipelineParallel"))
        if (board["provider"] == "NVIDIA" and len(devices) == 1 and not distributed
                and board["status"] not in {"partition", "capacity"}):
            analysis["gpuReference"] = benchmark_gpu.reference(uuid)
            analysis["bottleneck"] = diagnosis = gpu_diagnosis.analyze(history, uuid)
            if evidence := gpu_diagnosis.evidence(diagnosis):
                # The export has numeric reference limits only, no raw names or identifiers.
                limits = board.get("profile") or {}
                hardware = dict(evidence, publishedLimits={k: limits[k] for k in (
                    "units", "memoryGB", "bandwidthGBs", "l2MB", "powerW"
                ) if type(limits.get(k)) in (float, int)})
    attach_packet(analysis, "inference", [session_id, source, uuid, at, inventory], hardware)
    if analysis["packet"]:
        # The returned preview is mutable for direct Python callers.
        session.packets.append(analysis["packet"].copy())
    return analysis


def current_packet(source):
    """Resolve only trusted local data. A live review stays bound to the window open at approval."""
    from . import inference_live, training_workflow

    if not isinstance(source, dict) or not all(isinstance(v, str) and v for v in source.values()):
        raise Problem("Choose a training run or a live observation window.")
    if set(source) == {"session", "stamp"}:
        return inference_live.review_packet(source["session"], source["stamp"])
    if set(source) == {"path", "run"}:
        report = training_workflow.training_log(**source)["workflow"]
    elif set(source) == {"project", "run"}:
        report = training_workflow.training_workflow(**source)
    else:
        raise Problem("Choose a training run or a live observation window.")
    return report["analysis"]["packet"]
