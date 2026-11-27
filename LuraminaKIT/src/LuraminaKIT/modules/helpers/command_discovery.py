#!/usr/bin/env python3
"""Command discovery bookkeeping.

Parses incoming messages and builds the name/alias -> `CommandEntry` map from a
module's advertised manifest. Kept separate from Discord API glue -- see
`LuraminaKIT/HOWTO.md`.
"""

import logging
from typing import TYPE_CHECKING

# CategoryHelp is needed at runtime: pydantic evaluates CommandEntry's annotations.
from contractsKIT.manifest import CategoryHelp, RouteDescriptor

if TYPE_CHECKING:
    import discord

    from contractsKIT.manifest import ModuleManifest

logger = logging.getLogger(__name__)


class CommandEntry(RouteDescriptor):
    """A `RouteDescriptor` bound to the port and module that advertised it."""

    port: int
    module_name: str
    module_description: str
    category_help: dict[str, CategoryHelp]


def log_message(message: "discord.Message", level: int) -> None:
    """Log an incoming Discord message's metadata and content.

    Args:
        message: The message to log.
        level: Logging level (commands at INFO, other traffic at DEBUG).
    """
    if not logger.isEnabledFor(level):
        return
    guild_name: str = message.guild.name if message.guild is not None else ""
    channel_name: str = getattr(message.channel, "name", "")

    if message.attachments:
        for attachement in message.attachments:
            logger.log(
                level,
                "%s/%s - %s: %s (%s)",
                guild_name,
                channel_name,
                message.author.name,
                attachement.filename,
                attachement.content_type,
            )

    if message.content:
        logger.log(
            level, "%s/%s - %s: %s", guild_name, channel_name, message.author.name, message.content
        )


def parse_command(content: str, prefix: str) -> tuple[str, list[str]] | None:
    """Split a prefixed message into a command name and its arguments.

    Args:
        content: Raw message content.
        prefix: The bot's command prefix (e.g. `"!"`).

    Returns:
        `(command_name, command_args)`, lowercased name and whitespace-split arguments
        (spaces, tabs, newlines alike); `None` if `content` doesn't start with
        `prefix` immediately followed by a name (`!`, `! tb1`, `!!!` aren't commands).
    """
    if not content.startswith(prefix):
        return None

    rest = content[len(prefix) :]
    if not rest or rest[0].isspace():
        return None

    command_name, *command_args = rest.split()
    if not command_name.strip(prefix):
        return None
    return command_name.lower(), command_args


def build_commands(port: int, manifest: "ModuleManifest") -> dict[str, CommandEntry]:
    """Build a command-name -> `CommandEntry` map from a module's advertised manifest.

    Each route is registered under its own name *and* every alias it advertises,
    all pointing at the same `CommandEntry`. A name/alias that collides with one
    already claimed within this same module is logged and skipped rather than
    silently overwriting the earlier registration.

    Args:
        port: TCP port of the module that returned `manifest`.
        manifest: The module's advertised routes.

    Returns:
        Mapping of route name/alias to `CommandEntry`.
    """
    commands: dict[str, CommandEntry] = {}

    for route in manifest.routes:
        entry = CommandEntry.model_validate(
            {
                "port": port,
                "module_name": manifest.module_name,
                "module_description": manifest.description,
                "category_help": manifest.category_help,
                **route.model_dump(),
            }
        )

        for key in (route.name, *route.aliases):
            if key in commands:
                logger.warning(
                    "Module %s: command/alias %r collides with an existing one -- skipped",
                    manifest.module_name,
                    key,
                )
                continue
            commands[key] = entry

    return commands


def merge_module_commands(
    module_commands: "list[dict[str, CommandEntry]]",
) -> dict[str, CommandEntry]:
    """Merge several modules' command maps, the first module claiming a name keeping it.

    A blind `dict.update()` would let a later module silently shadow an earlier one's
    command/alias; the collision is logged and the first registration kept instead.

    Args:
        module_commands: Each module's map, in configuration order.

    Returns:
        The merged command-name -> `CommandEntry` map.
    """
    merged: dict[str, CommandEntry] = {}
    for commands in module_commands:
        for name, entry in commands.items():
            if name in merged:
                logger.warning(
                    "Module %s: command/alias %r is already registered by %s -- skipped",
                    entry.module_name,
                    name,
                    merged[name].module_name,
                )
                continue
            merged[name] = entry
    return merged
