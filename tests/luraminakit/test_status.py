"""`/status`: the CPU model probe and the embed built from host readings."""

import pathlib

import cpuinfo
import pytest

from LuraminaKIT.modules.helpers import host_metrics, status_embed
from LuraminaKIT.modules.helpers.host_metrics import GpuMetrics, HardwareInfo, HostSnapshot

CPUINFO = (
    "processor\t: 0\nvendor_id\t: AuthenticAMD\nmodel name\t: AMD Ryzen 9 5950X 16-Core Processor\n"
    + "\nprocessor\t: 1\nmodel name\t: Second Model\n"
)


def fake_cpuinfo(
    monkeypatch: pytest.MonkeyPatch, tmp_path: "pathlib.Path", content: str | None
) -> None:
    """Point the probe at a fake `/proc/cpuinfo`.

    Args:
        monkeypatch: Restores the real path afterwards.
        tmp_path: Where to write the file.
        content: The file's text; `None` for no file at all.
    """
    path = tmp_path / "cpuinfo"
    if content is not None:
        _ = path.write_text(content, encoding="utf-8")
    monkeypatch.setattr(host_metrics, "_PROC_CPUINFO", path)


def fake_py_cpuinfo(monkeypatch: pytest.MonkeyPatch, calls: list[str]) -> None:
    """Replace the slow py-cpuinfo probe with one that records its calls.

    Args:
        monkeypatch: Restores the real probe afterwards.
        calls: Gets one entry per call.
    """

    def get_cpu_info() -> dict[str, str]:
        """Answer a fixed CPU.

        Returns:
            py-cpuinfo's shape.
        """
        calls.append("py-cpuinfo")
        return {"brand_raw": "From py-cpuinfo"}

    monkeypatch.setattr(cpuinfo, "get_cpu_info", get_cpu_info)


# The private probes under test, named once (aliases, not wrappers that only forward a call).
linux_brand = host_metrics._linux_cpu_brand  # pyright: ignore[reportPrivateUsage]  # pylint: disable=protected-access  # the probe is private, tested directly
cpu_brand = host_metrics._cpu_brand  # pyright: ignore[reportPrivateUsage]  # pylint: disable=protected-access  # the probe is private, tested directly


def test_linux_brand_is_the_first_model_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: "pathlib.Path"
) -> None:
    """The first processor's `model name` is the answer, trimmed."""
    fake_cpuinfo(monkeypatch, tmp_path, CPUINFO)

    assert linux_brand() == "AMD Ryzen 9 5950X 16-Core Processor"


@pytest.mark.parametrize(
    "content", ["processor\t: 0\nHardware\t: BCM2835\n", "model name\t:\n", "", None]
)
def test_linux_brand_is_none_without_a_model_name(
    monkeypatch: pytest.MonkeyPatch, tmp_path: "pathlib.Path", content: str | None
) -> None:
    """No `model name` line (ARM boards), an empty one, an empty file or no file: `None`."""
    fake_cpuinfo(monkeypatch, tmp_path, content)

    assert linux_brand() is None


def test_linux_brand_is_none_when_the_file_is_unreadable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: "pathlib.Path"
) -> None:
    """An unreadable `/proc/cpuinfo` (a sandbox) is `None`, py-cpuinfo then decides."""
    fake_cpuinfo(monkeypatch, tmp_path, "model name\t: X\n")

    def refuse(path: pathlib.Path, *_args: object, **_kwargs: object) -> str:
        """Refuse to read, as a sandbox denying `/proc` does.

        Args:
            path: The file.
            *_args: Ignored.
            **_kwargs: Ignored.

        Raises:
            PermissionError: Always.
        """
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(pathlib.Path, "read_text", refuse)

    assert linux_brand() is None


def test_cpu_brand_skips_py_cpuinfo_when_proc_names_the_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: "pathlib.Path"
) -> None:
    """The ~1 s py-cpuinfo probe isn't run when `/proc/cpuinfo` already answers."""
    calls: list[str] = []
    fake_cpuinfo(monkeypatch, tmp_path, CPUINFO)
    fake_py_cpuinfo(monkeypatch, calls)

    assert cpu_brand() == "AMD Ryzen 9 5950X 16-Core Processor"
    assert calls == []


def test_cpu_brand_falls_back_to_py_cpuinfo(
    monkeypatch: pytest.MonkeyPatch, tmp_path: "pathlib.Path"
) -> None:
    """Without a model name in `/proc/cpuinfo`, py-cpuinfo is asked, once."""
    calls: list[str] = []
    fake_cpuinfo(monkeypatch, tmp_path, None)
    fake_py_cpuinfo(monkeypatch, calls)

    assert cpu_brand() == "From py-cpuinfo"
    assert calls == ["py-cpuinfo"]


def test_cpu_brand_is_none_when_py_cpuinfo_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: "pathlib.Path"
) -> None:
    """A crashing fallback probe never takes `/status` down."""

    def broken() -> dict[str, str]:
        """Fail like a missing OS tool would.

        Returns:
            Nothing: always raises.

        Raises:
            OSError: Always.
        """
        raise OSError("no sysctl")

    fake_cpuinfo(monkeypatch, tmp_path, None)
    monkeypatch.setattr(cpuinfo, "get_cpu_info", broken)

    assert cpu_brand() is None


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(0, "0m"), (59, "0m"), (3600, "1h 0m"), (86400, "1d 0h 0m"), (90061.9, "1d 1h 1m")],
)
def test_format_uptime(seconds: float, text: str) -> None:
    """Minutes always show; hours from the first hour; days from the first day."""
    assert status_embed._format_uptime(seconds) == text  # pyright: ignore[reportPrivateUsage]  # pylint: disable=protected-access


def snapshot(**fields: object) -> HostSnapshot:
    """Build host readings with only the mandatory values, plus `fields`.

    Args:
        **fields: Readings to set.

    Returns:
        The snapshot.
    """
    return HostSnapshot.model_validate(
        {"hardware": HardwareInfo(ram_total_gb=16), "memory_mb": 50, "cpu_percent": 12.5, **fields}
    )


def fields_of(readings: HostSnapshot) -> dict[str, str]:
    """Render the embed and list its fields.

    Args:
        readings: The host readings.

    Returns:
        Field name -> value.
    """
    embed = status_embed.build_status_embed(3, 7, 61, readings)
    return {str(field.name): str(field.value) for field in embed.fields}


def test_status_omits_unknown_readings() -> None:
    """Unknown CPU model, cores, clock, temperatures and GPUs leave no "N/A" line."""
    fields = fields_of(snapshot())

    assert fields == {
        "Bot": "Uptime: 1m\nCommands run: 7\nServers: 3\nMemory: 50.0 MB",
        "CPU": "Load: 12.5%",
        "RAM": "16.0 GB total",
    }


def test_status_shows_every_known_reading() -> None:
    """Known readings each get their line; two GPUs are numbered."""
    hardware = HardwareInfo(
        cpu_brand="Ryzen",
        cpu_physical_cores=8,
        cpu_logical_cores=16,
        cpu_max_ghz=4.9,
        ram_total_gb=32,
    )
    gpu = GpuMetrics(
        name="RTX", temp_celsius=55, power_watts=120, vram_used_mb=2048, vram_total_mb=8192
    )
    fields = fields_of(
        snapshot(
            hardware=hardware, cpu_temp_celsius=61.25, amd_gpu_temp_celsius=40, gpus=[gpu, gpu]
        )
    )

    assert fields["CPU"] == "Ryzen\n8 cores / 16 threads\nUp to 4.90 GHz\nLoad: 12.5%\nTemp: 61.2°C"
    assert fields["GPU 1"] == "RTX -- 8.0 GB VRAM\n55°C · 120W · 2.0/8.0 GB used"
    assert "GPU 2" in fields
    assert fields["GPU temp (AMD)"] == "40.0°C"


def test_single_gpu_without_readings_shows_its_name_only() -> None:
    """One GPU is just "GPU"; with no reading, only its name shows."""
    assert fields_of(snapshot(gpus=[GpuMetrics(name="RTX")]))["GPU"] == "RTX"
