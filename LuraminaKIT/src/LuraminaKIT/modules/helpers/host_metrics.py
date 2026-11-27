#!/usr/bin/env python3
"""Best-effort host system metrics for `/status`.

Every reading here degrades to `None`/`[]` rather than raising, on whatever
sensor/vendor combination the machine running LuraminaKIT doesn't have --
`psutil` implements no temperature sensors at all on Windows, a headless
server has no GPU, and this repo's own dev machine has neither. The
`/status` renderer (`status_embed.build_status_embed`) simply omits a
line whose value came back `None`/empty, rather than printing "N/A".

@author: Luraminaki
"""

import functools
import logging
import pathlib
from typing import TYPE_CHECKING, Any

import cpuinfo
import psutil
import pynvml
from pydantic import BaseModel

if TYPE_CHECKING:
    from collections.abc import Callable

logger = logging.getLogger(__name__)

# `sensors_temperatures()` keys that carry a CPU package/core temperature,
# across the vendors this has actually been seen on (Intel `coretemp`, AMD
# `k10temp`/`zenpower`). Linux-only -- `psutil` doesn't implement sensor
# readings on Windows at all.
_CPU_TEMP_SENSOR_KEYS = ("coretemp", "k10temp", "zenpower")
# Same mechanism, for a discrete AMD GPU's own hwmon entry -- exposed because
# the in-kernel `amdgpu` driver is a well-behaved Linux citizen that publishes
# into the same sysfs tree as CPU sensors. This is the one AMD GPU reading
# available without a vendor-specific dependency: hwmon doesn't expose power
# draw or VRAM usage the way Nvidia's NVML does, only temperature.
_AMD_GPU_TEMP_SENSOR_KEY = "amdgpu"


class GpuMetrics(BaseModel):
    """One Nvidia GPU's readings, via NVML.

    Attributes:
        name: The GPU's marketing name (e.g. "NVIDIA GeForce RTX 4080 SUPER").
        temp_celsius: Core temperature, or `None` if this specific reading failed.
        power_watts: Current board power draw, or `None` if this specific reading failed.
        vram_used_mb: VRAM currently in use, or `None` if this specific reading failed.
        vram_total_mb: Total VRAM on the card, or `None` if this specific reading failed.
    """

    name: str
    temp_celsius: float | None = None
    power_watts: float | None = None
    vram_used_mb: float | None = None
    vram_total_mb: float | None = None


class HardwareInfo(BaseModel):
    """Static host hardware capabilities.

    Collected once and cached, since none of this changes for the life of the process.

    Attributes:
        cpu_brand: The CPU's marketing name (e.g. "AMD Ryzen 9 5950X 16-Core
            Processor"), or `None` if neither `/proc/cpuinfo` nor
            `py-cpuinfo` could determine it.
        cpu_physical_cores: Physical core count, or `None` if undetermined.
        cpu_logical_cores: Logical core count (threads), or `None` if undetermined.
        cpu_max_ghz: Rated max clock speed in GHz, or `None` if undetermined.
        ram_total_gb: Total installed system RAM, in GiB.
    """

    cpu_brand: str | None = None
    cpu_physical_cores: int | None = None
    cpu_logical_cores: int | None = None
    cpu_max_ghz: float | None = None
    ram_total_gb: float


_PROC_CPUINFO = pathlib.Path("/proc/cpuinfo")


def _linux_cpu_brand() -> str | None:
    """Read the CPU model from `/proc/cpuinfo` (Linux, x86): 0.3 ms instead of ~1 s.

    Returns:
        The first non-empty `model name`, or `None` if there is no such file or line
        (other OSes, most ARM boards).
    """
    if not _PROC_CPUINFO.is_file():
        return None
    try:
        text = _PROC_CPUINFO.read_text(encoding="utf-8", errors="replace")
    except OSError as err:  # unreadable in some sandboxes
        logger.debug("Can't read %s -- %r", _PROC_CPUINFO, err)
        return None
    for line in text.splitlines():
        key, _, value = line.partition(":")
        brand = value.strip()
        if key.strip() == "model name" and brand:
            return brand
    return None


def _cpu_brand() -> str | None:
    """Name the CPU model, the fast way where possible.

    `py-cpuinfo` starts a second Python process to probe the CPU (~1.1 s measured), so
    it's only the fallback where `/proc/cpuinfo` doesn't name the model.

    Returns:
        The CPU model, or `None` if no probe could tell.
    """
    brand = _linux_cpu_brand()
    if brand is not None:
        return brand
    try:
        return cpuinfo.get_cpu_info().get("brand_raw")
    except Exception as err:  # pylint: disable=broad-exception-caught
        # `py-cpuinfo` has no documented exception surface (it shells out to
        # OS-specific tools internally) -- broad on purpose, this must never
        # take `/status` down with it.
        logger.debug("py-cpuinfo probe failed -- %r", err)
        return None


@functools.lru_cache(maxsize=1)
def static_hardware_info() -> HardwareInfo:
    """Collect this host's static hardware capabilities, cached after the first call.

    None of this (CPU model, core counts, RAM size) changes for the life of
    the process, so there's no reason to re-probe it on every `/status` call
    (see `_cpu_brand` for the slow part).

    Returns:
        Best-effort hardware info -- individual fields are `None` if their
        specific probe failed or isn't supported on this OS; never raises.
    """
    cpu_brand = _cpu_brand()
    freq = psutil.cpu_freq()
    cpu_max_ghz = (freq.max or freq.current) / 1000 if freq else None

    return HardwareInfo(
        cpu_brand=cpu_brand,
        cpu_physical_cores=psutil.cpu_count(logical=False),
        cpu_logical_cores=psutil.cpu_count(logical=True),
        cpu_max_ghz=cpu_max_ghz,
        ram_total_gb=psutil.virtual_memory().total / (1024**3),
    )


def prime_cpu_load() -> None:
    """Discard the meaningless first `cpu_percent()` reading.

    `psutil.cpu_percent(interval=None)` reports usage *since the previous
    call* -- the very first call in a process has nothing to compare against
    and always returns `0.0`. Call this once at startup (`setup_hook`), well
    before `/status` can be invoked, so the first real reading is meaningful.
    """
    _ = psutil.cpu_percent(interval=None)


def _sensor_average(readings: "dict[str, list[Any]]", keys: "tuple[str, ...]") -> float | None:
    """Average the temperature entries of the first sensor key present.

    Args:
        readings: `psutil.sensors_temperatures()` output.
        keys: Sensor keys to try, in order.

    Returns:
        The average reading, or `None` if none of `keys` has entries.
    """
    for key in keys:
        entries = readings.get(key)
        if entries:
            return sum(entry.current for entry in entries) / len(entries)
    return None


def _temperature_readings() -> "dict[str, list[Any]]":
    """Read every hwmon temperature sensor once.

    Returns:
        Sensor key -> entries; `{}` where `psutil` has no sensor support (Windows).
    """
    sensors_fn = getattr(psutil, "sensors_temperatures", None)
    return sensors_fn() if sensors_fn is not None else {}


def _nvml_read[T](read: "Callable[[], T]", what: str, gpu_name: str) -> T | None:
    """Run one NVML reading, `None` if this GPU doesn't support it.

    Args:
        read: The reading.
        what: What is read, for the debug log.
        gpu_name: The GPU, for the debug log.

    Returns:
        The reading, or `None` if NVML refused it.
    """
    try:
        return read()
    except pynvml.NVMLError as err:
        logger.debug("NVML %s read failed for %s -- %r", what, gpu_name, err)
        return None


def _gpu_metrics(index: int) -> GpuMetrics:
    """Read one Nvidia GPU (NVML must be initialized).

    Args:
        index: NVML device index.

    Returns:
        Its readings; each one `None` if unsupported.
    """
    handle = pynvml.nvmlDeviceGetHandleByIndex(index)
    raw_name = pynvml.nvmlDeviceGetName(handle)
    name = raw_name.decode() if isinstance(raw_name, bytes) else str(raw_name)
    # `int(...)` isn't a no-op cast: pynvml's `_PrintableStructure` transcodes fields
    # for printing, so basedpyright sees `.used`/`.total` as `bytes | str`.
    memory = _nvml_read(lambda: pynvml.nvmlDeviceGetMemoryInfo(handle), "memory", name)
    return GpuMetrics(
        name=name,
        temp_celsius=_nvml_read(
            lambda: float(pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)),
            "temperature",
            name,
        ),
        power_watts=_nvml_read(
            lambda: pynvml.nvmlDeviceGetPowerUsage(handle) / 1000,
            "power",
            name,  # mW -> W
        ),
        vram_used_mb=int(memory.used) / 2**20 if memory is not None else None,
        vram_total_mb=int(memory.total) / 2**20 if memory is not None else None,
    )


def nvidia_gpu_metrics() -> list[GpuMetrics]:
    """One `GpuMetrics` per Nvidia GPU detected via NVML.

    Returns:
        `[]` if no Nvidia driver/GPU is present on this machine -- NVML
        initialization failing is the expected, common case on an AMD-only
        or GPU-less system, not something worth logging above debug level.
    """
    try:
        pynvml.nvmlInit()
    except pynvml.NVMLError as err:
        logger.debug("NVML unavailable -- %r", err)
        return []

    try:
        return [_gpu_metrics(index) for index in range(pynvml.nvmlDeviceGetCount())]
    finally:
        pynvml.nvmlShutdown()


class HostSnapshot(BaseModel):
    """Everything `/status` shows about the host and the bot process, read at one time.

    Attributes:
        hardware: Static hardware capabilities.
        memory_mb: The bot process's own resident memory, in MiB.
        cpu_percent: Host-wide CPU utilization since the previous snapshot, 0-100.
        cpu_temp_celsius: Average CPU temperature, `None` if unavailable.
        amd_gpu_temp_celsius: Average AMD GPU temperature, `None` if unavailable.
        gpus: One entry per Nvidia GPU, `[]` if none.
    """

    hardware: HardwareInfo
    memory_mb: float
    cpu_percent: float
    cpu_temp_celsius: float | None = None
    amd_gpu_temp_celsius: float | None = None
    gpus: list[GpuMetrics] = []


def collect_snapshot() -> HostSnapshot:
    """Read every `/status` metric. Blocking (sensors, NVML): run it in a thread.

    Returns:
        The snapshot; unavailable readings are `None`/empty, never an error.
    """
    temperatures = _temperature_readings()
    return HostSnapshot(
        hardware=static_hardware_info(),
        memory_mb=psutil.Process().memory_info().rss / 2**20,
        cpu_percent=psutil.cpu_percent(interval=None),
        cpu_temp_celsius=_sensor_average(temperatures, _CPU_TEMP_SENSOR_KEYS),
        amd_gpu_temp_celsius=_sensor_average(temperatures, (_AMD_GPU_TEMP_SENSOR_KEY,)),
        gpus=nvidia_gpu_metrics(),
    )
