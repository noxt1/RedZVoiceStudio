"""Hardware profiles: Auto, Light, Balanced, Quality, Custom.

Every number in a profile is either sourced from a repository document or
explicitly ``UNVERIFIED``. Nothing here invents a requirement: a value that
was never measured carries ``source="UNVERIFIED"`` and a note saying so.

Sources used (all in this repository):
- ``Documentation/REPORTS/STAGE_3_1_HUMAN_LISTENING_PROTOCOL.md`` and
  ``ROADMAP.md`` Stage 1/5: T7 on the Stage Max -> fifine route, prefix
  P50 1448.6/1397.9/1479.2 ms vs baseline 2321.1/3032.7/4848.6 ms.
- Stage 5 memory report (``GPT_HANDOFF`` §7): Zonos load/unload peak ~6.3 GB
  VRAM, 5 cycles.
- ``Documentation/REPORTS/STREAMING_ENGINE_REAL_MODELS_2026-12-11.md`` §9:
  real ASR+MT+Zonos run, torch reserved 3244 -> 3248 MB.
- ``Documentation/REPORTS/STREAMING_MEMORY_ATTRIBUTION_2026-12-11.md``:
  VRAM reserved 3252 -> 3260 MB over 60 minutes.

The machine probe is honest: if VRAM/RAM cannot be read, the value is None
and the profile resolution says UNVERIFIED instead of guessing.
"""

from __future__ import annotations

import os
import platform as _platform
from dataclasses import dataclass, field
from typing import Any


# ---------------------------------------------------------------------------
# Machine probe
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MachineInfo:
    """What the machine really exposes; None means not measurable."""

    platform: str = ""
    arch: str = ""
    cpu_cores: int = 0
    ram_mb: int | None = None
    gpu_name: str = ""
    vram_mb: int | None = None
    cuda: bool = False
    source: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "platform": self.platform, "arch": self.arch,
            "cpu_cores": self.cpu_cores, "ram_mb": self.ram_mb,
            "gpu_name": self.gpu_name, "vram_mb": self.vram_mb,
            "cuda": self.cuda, "source": self.source,
        }


def probe_machine(*, torch_module: Any = None) -> MachineInfo:
    """Read real machine characteristics; never invent them.

    ``torch_module`` is injectable for tests. If torch is absent or reports
    no CUDA, GPU fields stay empty/None with a source explaining why.
    """
    platform_name = _platform.system().lower()
    arch = _platform.machine()
    cores = os.cpu_count() or 0
    ram_mb: int | None = None
    try:
        import ctypes

        class _MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        if platform_name == "windows":
            status = _MemoryStatus()
            status.dwLength = ctypes.sizeof(_MemoryStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                ram_mb = int(status.ullTotalPhys // (1024 * 1024))
        else:  # pragma: no cover - this product is Windows-first
            pages = os.sysconf("SC_PHYS_PAGES")
            page = os.sysconf("SC_PAGE_SIZE")
            ram_mb = int(pages * page // (1024 * 1024))
    except Exception:  # noqa: BLE001 - unavailable is a fact, not an error
        ram_mb = None

    gpu_name, vram_mb, cuda = "", None, False
    sources = ["os.cpu_count", "platform.machine"]
    if torch_module is not None:
        try:
            cuda = bool(torch_module.cuda.is_available())
            if cuda:
                gpu_name = str(torch_module.cuda.get_device_name(0))
                props = torch_module.cuda.get_device_properties(0)
                vram_mb = int(getattr(props, "total_memory", 0) // (1024 * 1024))
                sources.append("torch.cuda.get_device_properties")
        except Exception:  # noqa: BLE001
            cuda = False
    if ram_mb is not None:
        sources.append("GlobalMemoryStatusEx")
    if vram_mb is None:
        sources.append("VRAM UNVERIFIED (torch not available in this process)")
    return MachineInfo(platform=platform_name, arch=arch, cpu_cores=cores,
                       ram_mb=ram_mb, gpu_name=gpu_name, vram_mb=vram_mb,
                       cuda=cuda, source="; ".join(sources))


# ---------------------------------------------------------------------------
# Sourced values and profiles
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SourcedValue:
    """A value with its evidence class - never a bare number."""

    name: str
    value: Any
    unit: str = ""
    source: str = "UNVERIFIED"
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "value": self.value, "unit": self.unit,
                "source": self.source, "note": self.note}


MEASURED = "MEASURED"
DERIVED = "DERIVED"
ESTIMATED = "ESTIMATED"
UNVERIFIED = "UNVERIFIED"


@dataclass(frozen=True)
class HardwareProfile:
    profile_id: str
    title: str
    description: str = ""
    device: str = "auto"
    asr_provider: str = ""
    mt_provider: str = ""
    tts_provider: str = ""
    tts_mode: str = "full"
    requirements: tuple[SourcedValue, ...] = ()
    limitations: tuple[str, ...] = ()

    def requirement(self, name: str) -> SourcedValue | None:
        for item in self.requirements:
            if item.name == name:
                return item
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "profile_id": self.profile_id,
            "title": self.title,
            "description": self.description,
            "device": self.device,
            "asr_provider": self.asr_provider,
            "mt_provider": self.mt_provider,
            "tts_provider": self.tts_provider,
            "tts_mode": self.tts_mode,
            "requirements": [r.to_dict() for r in self.requirements],
            "limitations": list(self.limitations),
        }


# Shared, sourced requirement rows.
_ZONOS_VRAM = SourcedValue(
    "tts_peak_vram", 6300, "MB", MEASURED,
    "Stage 5: Zonos load/unload peak ~6.3 GB VRAM over 5 cycles")
_PIPELINE_VRAM = SourcedValue(
    "pipeline_reserved_vram", 3252, "MB", MEASURED,
    "2026-12-11 real ASR+MT+Zonos: torch reserved 3244-3260 MB (soak)")
_MIN_GPU_VRAM = SourcedValue(
    "min_gpu_vram", 8192, "MB", DERIVED,
    "derived from the measured ~6.3 GB Zonos peak plus ASR/MT/driver "
    "headroom; not a guarantee")
_T7_PREFIX = SourcedValue(
    "t7_prefix_p50", (1448.6, 1397.9, 1479.2), "ms", MEASURED,
    "Stage 3.1, Station Max -> fifine; one machine, one route")
_T7_FULL = SourcedValue(
    "t7_full_p50", (2321.1, 3032.7, 4848.6), "ms", MEASURED,
    "Stage 3.1 baseline on the same route")
_NO_500MS = SourcedValue(
    "t7_target_500ms", False, "", UNVERIFIED,
    "the 500 ms target was never reached; no claim without a hardware run")
_OWNER_LISTENING = SourcedValue(
    "human_listening", "INCONCLUSIVE", "", UNVERIFIED,
    "D-36: 2/2 decided pairs, p=0.5, 1/120 scales, one listener; owner "
    "reported no significant audible difference/degradation, which is not "
    "statistical proof of superiority")

_LIGHT = HardwareProfile(
    profile_id="light",
    title="Light",
    description="Weak PC / small GPU: smaller ASR, CPU MT, full-generation TTS.",
    device="auto",
    asr_provider="asr.faster-whisper-small",
    mt_provider="mt.opus-mt",
    tts_provider="tts.zonos3-mini",
    tts_mode="full",
    requirements=(_T7_FULL, _OWNER_LISTENING),
    limitations=(
        "smaller ASR is a quality trade-off; WER on this profile is UNVERIFIED",
        "low-VRAM behaviour was never measured on a weaker machine",
        "Zonos on CPU is slow; TTFA UNVERIFIED",
    ),
)

_BALANCED = HardwareProfile(
    profile_id="balanced",
    title="Balanced",
    description="Default on a 16 GB GPU: large-v3-turbo ASR + Zonos prefix "
                "(preferred experimental mode).",
    device="cuda",
    asr_provider="asr.faster-whisper-large-v3-turbo",
    mt_provider="mt.opus-mt",
    tts_provider="tts.zonos3-mini",
    tts_mode="prefix",
    requirements=(_ZONOS_VRAM, _PIPELINE_VRAM, _MIN_GPU_VRAM,
                  _T7_PREFIX, _T7_FULL, _NO_500MS, _OWNER_LISTENING),
    limitations=(
        "prefix is preferred by owner decision, not proven better by listening",
        "one TTS model in memory: both directions still serialize synthesis",
        "T7 on the owner's headset is UNVERIFIED",
    ),
)

_QUALITY = HardwareProfile(
    profile_id="quality",
    title="Quality",
    description="16 GB GPU: large-v3-turbo ASR + Zonos full synthesis "
                "(kept, verified fallback).",
    device="cuda",
    asr_provider="asr.faster-whisper-large-v3-turbo",
    mt_provider="mt.opus-mt",
    tts_provider="tts.zonos3-mini",
    tts_mode="full",
    requirements=(_ZONOS_VRAM, _PIPELINE_VRAM, _MIN_GPU_VRAM,
                  _T7_FULL, _NO_500MS, _OWNER_LISTENING),
    limitations=(
        "full synthesis is the verified fallback, not the fastest mode",
        "quality mode adds ASR verification attempts; latency is higher",
    ),
)

_AUTO = HardwareProfile(
    profile_id="auto",
    title="Auto",
    description="Pick the highest profile the measured machine can hold.",
    device="auto",
    requirements=(_ZONOS_VRAM, _PIPELINE_VRAM, _MIN_GPU_VRAM,
                  _NO_500MS, _OWNER_LISTENING),
    limitations=("resolution needs a real machine probe; unknown VRAM -> "
                 "UNVERIFIED, never an invented requirement",),
)

_CUSTOM = HardwareProfile(
    profile_id="custom",
    title="Custom",
    description="User-selected providers; validated against the registry.",
    device="auto",
    limitations=("a custom profile is a user setting, not a measured "
                 "configuration; compatibility is checked per provider",),
)


class HardwareProfileCatalog:
    """Five profiles with explicit, sourced requirements."""

    def __init__(self, profiles: tuple[HardwareProfile, ...] | None = None
                 ) -> None:
        values = profiles or (_AUTO, _LIGHT, _BALANCED, _QUALITY, _CUSTOM)
        self._profiles = {p.profile_id: p for p in values}

    def ids(self) -> tuple[str, ...]:
        return tuple(self._profiles)

    def get(self, profile_id: str) -> HardwareProfile:
        key = str(profile_id or "auto").lower()
        if key not in self._profiles:
            raise KeyError(f"unknown hardware profile: {profile_id}")
        return self._profiles[key]

    def resolve_auto(self, machine: MachineInfo) -> HardwareProfile:
        """Highest profile the *measured* machine can hold.

        Unknown VRAM resolves to Light with an explicit UNVERIFIED note; it
        never pretends a GPU requirement was met.
        """
        vram = machine.vram_mb
        if vram is None or not machine.cuda:
            return self.get("light")
        if vram >= 8192:
            return self.get("balanced")
        if vram >= 4096:
            return self.get("light")
        return self.get("light")

    def available_on(self, machine: MachineInfo) -> list[str]:
        """Profiles whose sourced GPU requirement is met by the probe."""
        vram = machine.vram_mb or 0
        available = ["light", "custom"]
        if machine.cuda and vram >= 8192:
            available.extend(["balanced", "quality", "auto"])
        elif machine.cuda and vram >= 4096:
            available.append("auto")
        return available

    def resolve(self, profile_id: str, machine: MachineInfo) -> HardwareProfile:
        if str(profile_id or "auto").lower() == "auto":
            return self.resolve_auto(machine)
        return self.get(profile_id)

    def validate_custom(self, profile: HardwareProfile,
                        registry: Any) -> tuple[bool, list[str]]:
        """A custom profile may only name providers that really exist."""
        errors: list[str] = []
        for stage, provider_id in (("asr", profile.asr_provider),
                                   ("mt", profile.mt_provider),
                                   ("tts", profile.tts_provider)):
            if not provider_id:
                continue
            if registry.get(stage, provider_id) is None:
                errors.append(f"unknown {stage} provider: {provider_id}")
        if profile.tts_mode == "prefix" and profile.tts_provider:
            record = registry.get("tts", profile.tts_provider)
            if record is not None and not record.capabilities.supports_tts_mode("prefix"):
                errors.append(
                    f"{profile.tts_provider} does not implement prefix streaming")
        return (not errors), errors

    def snapshot(self) -> list[dict[str, Any]]:
        return [p.to_dict() for p in self._profiles.values()]


__all__ = [
    "MachineInfo", "probe_machine", "SourcedValue", "HardwareProfile",
    "HardwareProfileCatalog", "MEASURED", "DERIVED", "ESTIMATED",
    "UNVERIFIED",
]
