#!/usr/bin/env python3
"""`/status` reply rendering.

Kept separate from Discord API glue -- see `LuraminaKIT/HOWTO.md`. Independent of
command discovery/dispatch/help: this module only turns bot/host metrics into a
`discord.Embed`. Every host-metrics line is best-effort and omitted entirely when
unavailable (`None`/empty), rather than printed as "N/A" -- see `host_metrics`'s
module docstring for why (Windows has no sensor readings at all, a headless box has
no GPU, etc.).
"""

from typing import TYPE_CHECKING

import discord

if TYPE_CHECKING:
    from LuraminaKIT.modules.helpers.host_metrics import GpuMetrics, HostSnapshot

_SECONDS_PER_DAY = 86400
_SECONDS_PER_HOUR = 3600
_SECONDS_PER_MINUTE = 60
_MIB_PER_GIB = 1024


def _format_uptime(seconds: float) -> str:
    """Render a duration as a compact `1d 2h 3m` string.

    Args:
        seconds: Duration in seconds.

    Returns:
        The formatted duration, always including minutes even if `0m` (so a
        freshly-started bot doesn't report a blank uptime).
    """
    days, remainder = divmod(int(seconds), _SECONDS_PER_DAY)
    hours, remainder = divmod(remainder, _SECONDS_PER_HOUR)
    minutes = remainder // _SECONDS_PER_MINUTE

    parts = [f"{days}d"] if days else []
    if hours or days:
        parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    return " ".join(parts)


def _cpu_lines(snapshot: "HostSnapshot") -> list[str]:
    """Describe the CPU: model, cores, clock, load and temperature when known.

    Args:
        snapshot: Host readings.

    Returns:
        One line per known fact.
    """
    hardware = snapshot.hardware
    lines: list[str] = []
    if hardware.cpu_brand:
        lines.append(hardware.cpu_brand)
    if hardware.cpu_physical_cores and hardware.cpu_logical_cores:
        lines.append(f"{hardware.cpu_physical_cores} cores / {hardware.cpu_logical_cores} threads")
    if hardware.cpu_max_ghz:
        lines.append(f"Up to {hardware.cpu_max_ghz:.2f} GHz")
    lines.append(f"Load: {snapshot.cpu_percent:.1f}%")
    if snapshot.cpu_temp_celsius is not None:
        lines.append(f"Temp: {snapshot.cpu_temp_celsius:.1f}°C")
    return lines


def _gpu_text(gpu: "GpuMetrics") -> str:
    """Describe one Nvidia GPU: name and VRAM, then its live readings when known.

    Args:
        gpu: The GPU's readings.

    Returns:
        A header line, plus a details line if any reading is available.
    """
    header = gpu.name
    if gpu.vram_total_mb is not None:
        header += f" -- {gpu.vram_total_mb / _MIB_PER_GIB:.1f} GB VRAM"

    details: list[str] = []
    if gpu.temp_celsius is not None:
        details.append(f"{gpu.temp_celsius:.0f}°C")
    if gpu.power_watts is not None:
        details.append(f"{gpu.power_watts:.0f}W")
    if gpu.vram_used_mb is not None and gpu.vram_total_mb is not None:
        used, total = gpu.vram_used_mb / _MIB_PER_GIB, gpu.vram_total_mb / _MIB_PER_GIB
        details.append(f"{used:.1f}/{total:.1f} GB used")

    return "\n".join([header, " · ".join(details)]) if details else header


def build_status_embed(
    guild_count: int, commands_run: int, uptime_seconds: float, snapshot: "HostSnapshot"
) -> discord.Embed:
    """Build the `/status` reply as a Discord embed, grouped into Bot/CPU/RAM/GPU fields.

    Args:
        guild_count: Number of guilds the bot is currently in.
        commands_run: Number of module commands dispatched since startup.
        uptime_seconds: Seconds since the bot's `setup_hook` ran.
        snapshot: Host and process readings, from `host_metrics.collect_snapshot`.

    Returns:
        A ready-to-send `discord.Embed`.
    """
    embed = discord.Embed(
        title="LuraminaKIT status", color=discord.Color.blurple(), timestamp=discord.utils.utcnow()
    )
    bot_lines = [
        f"Uptime: {_format_uptime(uptime_seconds)}",
        f"Commands run: {commands_run}",
        f"Servers: {guild_count}",
        # The bot process only, not the modulesKIT services (separate processes).
        f"Memory: {snapshot.memory_mb:.1f} MB",
    ]
    _ = embed.add_field(name="Bot", value="\n".join(bot_lines), inline=True)
    _ = embed.add_field(name="CPU", value="\n".join(_cpu_lines(snapshot)), inline=True)
    _ = embed.add_field(
        name="RAM", value=f"{snapshot.hardware.ram_total_gb:.1f} GB total", inline=True
    )

    for index, gpu in enumerate(snapshot.gpus, start=1):
        name = "GPU" if len(snapshot.gpus) == 1 else f"GPU {index}"
        _ = embed.add_field(name=name, value=_gpu_text(gpu), inline=False)

    if snapshot.amd_gpu_temp_celsius is not None:
        _ = embed.add_field(
            name="GPU temp (AMD)", value=f"{snapshot.amd_gpu_temp_celsius:.1f}°C", inline=True
        )
    return embed
