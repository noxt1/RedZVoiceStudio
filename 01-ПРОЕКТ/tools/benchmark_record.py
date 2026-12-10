"""I-04 benchmark record: schema, validator, percentile aggregation.

A record is a JSON object describing one benchmark claim. Validation checks
structure and honesty rules - level versus synthetic source, explicit
``NOT MEASURED`` instead of guessed numbers - not whether a number is good.
A valid record may still describe a bad run.

Rules encoded here (from the parallel work plan section 9):

* TTFA is a TTS-internal mark and is never presented as end-to-end latency;
  ``first_audible_ms`` (T7) is a separate field and stays ``NOT MEASURED`` when
  there was no acoustic detection.
* L1/L2 are synthetic by definition: model ``none``, no audible-start claim,
  no VRAM number. L3-L5 need a real model, so ``model: none`` there is an error.
* A missing field is invalid; an unmeasured value must be written explicitly.

CLI::

    python tools/benchmark_record.py template --level L2 --out record.json
    python tools/benchmark_record.py validate record.json
    python tools/benchmark_record.py aggregate 1 2 3 4
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys

NOT_MEASURED = "NOT MEASURED"
RECORD_VERSION = 1
LEVELS = ("L1", "L2", "L3", "L4", "L5")
SYNTHETIC_LEVELS = ("L1", "L2")
WARM_COLD = ("warm", "cold")

REQUIRED_FIELDS = (
    "record_version", "level", "commit_sha", "model", "revision",
    "generation_params", "hardware", "warm_cold", "run_count",
    "p50", "p90", "p95", "ttfa_ms", "first_audible_ms", "cadence_ms",
    "underrun", "dropped", "total_duration_ms", "ram_mb", "vram_mb",
)
GENERATION_PARAM_KEYS = (
    "seed", "temperature", "max_tokens", "codebooks", "chunk_policy",
)
HARDWARE_KEYS = (
    "gpu", "cpu", "ram_mb", "audio_devices", "driver", "shared_gpu_note",
)

_SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")


class BenchmarkRecordError(ValueError):
    """Raised by assert_valid: the record violates the I-04 schema."""


def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _is_measured(value) -> bool:
    return _is_number(value) or value == NOT_MEASURED


def _is_filled(value) -> bool:
    """A JSON scalar with content (generation params may be strings)."""
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    return isinstance(value, (int, float, bool))


def _check_non_negative(name: str, value, errors: list[str]) -> None:
    if not _is_measured(value):
        errors.append(f"{name}: expected a number or {NOT_MEASURED!r}")
    elif _is_number(value) and value < 0:
        errors.append(f"{name}: must be >= 0, got {value!r}")


def _check_distribution(name: str, dist, errors: list[str]) -> None:
    if not isinstance(dist, dict) or not dist:
        errors.append(f"{name}: expected a non-empty object of metric -> value")
        return
    for metric, value in dist.items():
        if not isinstance(metric, str) or not metric:
            errors.append(f"{name}: metric names must be non-empty strings")
        if not _is_measured(value):
            errors.append(
                f"{name}[{metric!r}]: expected a number or {NOT_MEASURED!r}")
        elif _is_number(value) and value < 0:
            errors.append(f"{name}[{metric!r}]: must be >= 0")


def validate_record(record) -> list[str]:
    """Return a list of schema violations; an empty list means valid."""
    errors: list[str] = []
    if not isinstance(record, dict):
        return ["record must be a JSON object"]
    for name in REQUIRED_FIELDS:
        if name not in record:
            errors.append(f"missing required field: {name}")
    if errors:
        return errors

    if record["record_version"] != RECORD_VERSION:
        errors.append(f"record_version: expected {RECORD_VERSION}")
    level = record["level"]
    if level not in LEVELS:
        errors.append(f"level: expected one of {LEVELS}")

    commit = record["commit_sha"]
    if not isinstance(commit, str) or not _SHA_RE.match(commit):
        errors.append("commit_sha: expected 7-40 lowercase hex characters")

    model = record["model"]
    revision = record["revision"]
    if not isinstance(model, str) or not model:
        errors.append("model: expected a non-empty string ('none' for synthetic)")
        model = ""
    if not isinstance(revision, str) or not revision:
        errors.append("revision: expected a non-empty string ('none' for synthetic)")
    synthetic = model == "none"
    if synthetic and revision != "none":
        errors.append("revision: model 'none' requires revision 'none'")
    if not synthetic and revision == "none":
        errors.append("revision: a real model needs a pinned revision, not 'none'")
    if level in SYNTHETIC_LEVELS and not synthetic:
        errors.append(
            f"level {level}: L1/L2 are synthetic levels; model must be 'none'")
    if level in ("L3", "L4", "L5") and synthetic:
        errors.append(
            f"level {level}: real-model level cannot have model 'none'")

    generation = record["generation_params"]
    if not isinstance(generation, dict):
        errors.append("generation_params: expected an object")
    else:
        for key in GENERATION_PARAM_KEYS:
            if key not in generation:
                errors.append(f"generation_params: missing {key}")
            elif not _is_filled(generation[key]):
                errors.append(
                    f"generation_params[{key!r}]: expected a value or "
                    f"{NOT_MEASURED!r}")

    hardware = record["hardware"]
    if not isinstance(hardware, dict):
        errors.append("hardware: expected an object")
    else:
        for key in HARDWARE_KEYS:
            if key not in hardware:
                errors.append(f"hardware: missing {key}")
            elif hardware[key] is None or hardware[key] == "":
                errors.append(
                    f"hardware[{key!r}]: write a value or {NOT_MEASURED!r}")

    if record["warm_cold"] not in WARM_COLD:
        errors.append(f"warm_cold: expected one of {WARM_COLD}")

    run_count = record["run_count"]
    if not isinstance(run_count, dict):
        errors.append("run_count: expected {'n': int >= 1, 'aggregation': str}")
    else:
        n = run_count.get("n")
        if not isinstance(n, int) or isinstance(n, bool) or n < 1:
            errors.append("run_count.n: expected int >= 1")
        aggregation = run_count.get("aggregation")
        if not isinstance(aggregation, str) or not aggregation:
            errors.append("run_count.aggregation: expected a non-empty string")

    groups: dict[str, dict] = {}
    for name in ("p50", "p90", "p95"):
        _check_distribution(name, record[name], errors)
        groups[name] = record[name] if isinstance(record[name], dict) else {}
    metrics = set(groups["p50"]) | set(groups["p90"]) | set(groups["p95"])
    for metric in sorted(metrics):
        values = []
        for name in ("p50", "p90", "p95"):
            value = groups[name].get(metric)
            if not _is_number(value):
                errors.append(
                    f"percentiles[{metric!r}]: {name} must be measured when "
                    "the metric is present")
                values = []
                break
            values.append(float(value))
        if values and not (values[0] <= values[1] <= values[2]):
            errors.append(
                f"percentiles[{metric!r}]: require p50 <= p90 <= p95, "
                f"got {values}")

    _check_non_negative("ttfa_ms", record["ttfa_ms"], errors)
    _check_non_negative("first_audible_ms", record["first_audible_ms"], errors)
    if level in SYNTHETIC_LEVELS and _is_number(record["first_audible_ms"]):
        errors.append(
            "first_audible_ms: L1/L2 cannot claim an audible start - that is "
            "L4/T7 evidence; write NOT MEASURED")

    cadence = record["cadence_ms"]
    if not isinstance(cadence, dict):
        errors.append("cadence_ms: expected {'p50': ..., 'p90': ..., 'p95': ...}")
    else:
        for key in ("p50", "p90", "p95"):
            if key not in cadence:
                errors.append(f"cadence_ms: missing {key}")
            else:
                _check_non_negative(f"cadence_ms[{key!r}]", cadence[key], errors)
        if all(_is_number(cadence.get(key)) for key in ("p50", "p90", "p95")):
            values = [float(cadence[k]) for k in ("p50", "p90", "p95")]
            if not (values[0] <= values[1] <= values[2]):
                errors.append(
                    f"cadence_ms: require p50 <= p90 <= p95, got {values}")

    for name in ("underrun", "dropped"):
        block = record[name]
        if not isinstance(block, dict) or "count" not in block \
                or "frames" not in block:
            errors.append(f"{name}: expected {{'count': int, 'frames': int}}")
            continue
        for key in ("count", "frames"):
            value = block[key]
            if not isinstance(value, int) or isinstance(value, bool) \
                    or value < 0:
                errors.append(f"{name}.{key}: expected int >= 0")

    duration = record["total_duration_ms"]
    if not _is_number(duration) or duration < 0:
        errors.append("total_duration_ms: expected a number >= 0")

    _check_non_negative("ram_mb", record["ram_mb"], errors)
    _check_non_negative("vram_mb", record["vram_mb"], errors)
    if level in SYNTHETIC_LEVELS and record["vram_mb"] != NOT_MEASURED:
        errors.append(
            "vram_mb: L1/L2 must write NOT MEASURED - synthetic tests use no GPU")

    return errors


def assert_valid(record) -> None:
    errors = validate_record(record)
    if errors:
        raise BenchmarkRecordError(
            "invalid benchmark record:\n- " + "\n- ".join(errors))


def percentile(values, p: float) -> float:
    """Nearest-rank percentile (no interpolation, deterministic)."""
    ordered = sorted(float(v) for v in values)
    if not ordered:
        raise ValueError("percentile() needs at least one value")
    rank = max(1, math.ceil(float(p) / 100.0 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]


def aggregate(values) -> dict:
    """P50/P90/P95 plus count/min/max - the I-04 aggregation block."""
    numbers = [float(v) for v in values]
    if not numbers:
        raise ValueError("aggregate() needs at least one value")
    return {
        "count": len(numbers),
        "p50": percentile(numbers, 50),
        "p90": percentile(numbers, 90),
        "p95": percentile(numbers, 95),
        "min": min(numbers),
        "max": max(numbers),
    }


def make_record(level: str = "L2", **overrides) -> dict:
    """A complete record template; overrides replace whole top-level fields."""
    record = {
        "record_version": RECORD_VERSION,
        "level": level,
        "commit_sha": "8de9f63",
        "model": "none",
        "revision": "none",
        "generation_params": {
            "seed": 7,
            "temperature": NOT_MEASURED,
            "max_tokens": NOT_MEASURED,
            "codebooks": 1,
            "chunk_policy": "incremental 240-frame chunks",
        },
        "hardware": {
            "gpu": NOT_MEASURED,
            "cpu": "test-host",
            "ram_mb": NOT_MEASURED,
            "audio_devices": "none",
            "driver": "none",
            "shared_gpu_note": "no GPU used",
        },
        "warm_cold": "cold",
        "run_count": {"n": 1, "aggregation": "single run"},
        "p50": {"first_chunk_ms": 20.0, "inter_chunk_ms": 10.0},
        "p90": {"first_chunk_ms": 20.0, "inter_chunk_ms": 10.0},
        "p95": {"first_chunk_ms": 20.0, "inter_chunk_ms": 10.0},
        "ttfa_ms": NOT_MEASURED,
        "first_audible_ms": NOT_MEASURED,
        "cadence_ms": {"p50": 10.0, "p90": 10.0, "p95": 10.0},
        "underrun": {"count": 0, "frames": 0},
        "dropped": {"count": 0, "frames": 0},
        "total_duration_ms": 80.0,
        "ram_mb": NOT_MEASURED,
        "vram_mb": NOT_MEASURED,
    }
    record.update(overrides)
    return record


def record_digest(record: dict) -> str:
    """Stable digest for reproducibility: same record -> same digest."""
    blob = json.dumps(record, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    template = sub.add_parser("template", help="print a record template")
    template.add_argument("--level", choices=LEVELS, default="L2")
    template.add_argument("--out", help="write to a file instead of stdout")

    validate = sub.add_parser("validate", help="validate a record JSON file")
    validate.add_argument("path")

    agg = sub.add_parser("aggregate", help="P50/P90/P95 of raw values")
    agg.add_argument("values", nargs="+", type=float)

    args = parser.parse_args(argv)
    if args.command == "template":
        payload = json.dumps(make_record(args.level), indent=2,
                             ensure_ascii=False)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as handle:
                handle.write(payload + "\n")
            print(args.out)
        else:
            print(payload)
        return 0
    if args.command == "validate":
        with open(args.path, encoding="utf-8") as handle:
            record = json.load(handle)
        errors = validate_record(record)
        if errors:
            for error in errors:
                print(f"INVALID: {error}", file=sys.stderr)
            return 1
        print("OK")
        return 0
    print(json.dumps(aggregate(args.values), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
