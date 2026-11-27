#!/usr/bin/env python3
"""Discord client: wires Discord's events to command discovery, dispatch and replies.

Created on Mon Nov 10 18:05:32 2025

@author: Luraminaki
"""

import asyncio
import io
import logging
import time
from typing import TYPE_CHECKING, Any, override

import aiohttp
import discord
import pydantic
from discord import app_commands

from contractsKIT.envelope import StatusFunction
from contractsKIT.manifest import ModuleManifest
from LuraminaKIT.modules.helpers import host_metrics, req_mngr
from LuraminaKIT.modules.helpers.command_discovery import (
    build_commands,
    log_message,
    merge_module_commands,
    parse_command,
)
from LuraminaKIT.modules.helpers.command_dispatch import fetch_attachments, process_command
from LuraminaKIT.modules.helpers.command_help import build_help_text, suggest_command
from LuraminaKIT.modules.helpers.message_chunking import chunk_message
from LuraminaKIT.modules.helpers.settings import Settings
from LuraminaKIT.modules.helpers.status_embed import build_status_embed

if TYPE_CHECKING:
    from LuraminaKIT.modules.helpers.command_discovery import CommandEntry
    from LuraminaKIT.modules.helpers.settings import ModuleEntry

logger = logging.getLogger(__name__)

ACTIVITY_REFRESH_SECONDS = 3600
#: What Discord shows under `/help`'s `path` parameter (Discord cuts it at 100 characters).
HELP_PATH_DESCRIPTION = "Command or category to open, e.g. tb1 or tb1.item. Empty: everything."


class DiscordClient(discord.Client):
    """Discord client that discovers modulesKIT commands and proxies messages to them.

    The "intelligence" behind each event (parsing/discovery, dispatching, `/help`
    and `/status` rendering, message chunking) lives in `modules.helpers`'
    `command_discovery`/`command_dispatch`/`command_help`/`status_embed`/
    `message_chunking` — this class only wires Discord's event hooks to that
    logic and performs the actual Discord API calls (typing indicator, sending
    messages).
    """

    def __init__(
        self,
        *,
        intents: discord.Intents,
        custom_config: Settings | None = None,
        **options: Any,
    ) -> None:
        """Read bot settings and initialize `discord.Client`.

        Args:
            intents: Gateway intents, forwarded to `discord.Client`.
            custom_config: Bot settings; defaults to `Settings()`.
            **options: Forwarded to `discord.Client`.
        """
        super().__init__(intents=intents, **options)
        self.custom_config: Settings = custom_config or Settings()
        self.prefix: str = self.custom_config.bot_params.cmd_prefix
        self.modules_base_route: str = self.custom_config.bot_params.modules_base_route
        self.modules_api_routes: str = self.custom_config.bot_params.modules_api_routes
        # Replaced as a whole by `get_modules`, never edited in place: a message
        # arriving during a reload sees the old map or the new one, never a partial one.
        self.commands: dict[str, CommandEntry] = {}

        # One session for the process's whole life (one connection pool, keep-alive):
        # opened in `setup_hook`, closed in `close`.
        self.http_session: aiohttp.ClientSession | None = None
        self.bg_task: asyncio.Task[None] | None = None
        # `time.monotonic()`, so a system clock change can't make uptime jump.
        self.start_time: float = 0.0
        self.commands_run: int = 0
        self.owner_id: int | None = None  # gates `/reload`; fetched in `setup_hook`
        self._synced_guilds: set[int] = set()

        # Admin/utility commands (help/status/reload) are slash-only: one way to
        # reach them, and no collision with modules' names (Discord scopes slash
        # commands per application). Module commands stay `!`-prefixed: there are
        # far too many for a slash-command tree, and new ones are added by a pure
        # data change, which re-registering slash commands would undo.
        self.tree: app_commands.CommandTree = app_commands.CommandTree(self)
        self._register_slash_commands()

    def _register_slash_commands(self) -> None:
        """Register `/help`, `/status`, `/reload` on `self.tree` (published by `_sync_guild`)."""

        @self.tree.command(name="help", description="List available commands.")
        # What Discord shows under the parameter: set here, not read from the docstring,
        # so rewording the docstring can't change what users see.
        @app_commands.describe(path=HELP_PATH_DESCRIPTION)
        async def slash_help(interaction: discord.Interaction, path: str = "") -> None:
            """Answer `/help [path]` with the command tree at `path`.

            Args:
                interaction: The slash-command interaction.
                path: Dotted command or category to open (`tb1.item`); empty for the root.
            """
            await self._send_interaction(
                interaction, build_help_text(self.commands, self.prefix, path.lower())
            )

        @self.tree.command(
            name="status",
            description="Show uptime, commands run, memory/CPU/GPU usage, and server count.",
        )
        async def slash_status(interaction: discord.Interaction) -> None:
            """Answer `/status` with the bot's uptime, usage and host metrics.

            Args:
                interaction: The slash-command interaction.
            """
            # Sensors and NVML block: read them off the event loop.
            snapshot = await asyncio.to_thread(host_metrics.collect_snapshot)
            uptime_seconds = time.monotonic() - self.start_time
            embed = build_status_embed(
                len(self.guilds), self.commands_run, uptime_seconds, snapshot
            )
            _ = await interaction.response.send_message(embed=embed)

        @self.tree.command(
            name="reload", description="Re-poll every configured module for new/changed commands."
        )
        async def slash_reload(interaction: discord.Interaction) -> None:
            """Re-poll every module's routes, for the bot owner only.

            Args:
                interaction: The slash-command interaction.
            """
            if interaction.user.id != self.owner_id:
                _ = await interaction.response.send_message(
                    "Only the bot owner can run this.", ephemeral=True
                )
                return
            # Polling can outlast Discord's 3 s deadline to answer an interaction:
            # acknowledge first, reply when done.
            _ = await interaction.response.defer(thinking=True)
            await self.get_modules()
            _ = await interaction.followup.send(
                f"Reloaded -- {len(self.commands)} command names/aliases known."
            )

    def _session(self) -> aiohttp.ClientSession:
        """Return the shared HTTP session.

        Returns:
            The session opened by `setup_hook`.

        Raises:
            RuntimeError: If called before `setup_hook`.
        """
        if self.http_session is None:
            raise RuntimeError("The HTTP session is opened in setup_hook(), which hasn't run")
        return self.http_session

    async def _poll_module(self, module: "ModuleEntry") -> "dict[str, CommandEntry]":
        """Fetch one module's manifest and turn it into its command map.

        Args:
            module: The module to poll.

        Returns:
            Its commands; `{}` if it's unreachable or its manifest is invalid (logged),
            so one broken module never keeps the others from loading.
        """
        route = f"{self.modules_base_route}:{module.port}{module.prefix}{self.modules_api_routes}"
        resp = await req_mngr.request(self._session(), route)
        if resp.status != StatusFunction.SUCCESS:
            logger.error("Module %s: %s", module.name, resp.error)
            return {}
        try:
            manifest = ModuleManifest.model_validate(resp.data)
        except pydantic.ValidationError as err:
            logger.error("Module %s: invalid manifest -- %s", module.name, err)
            return {}
        logger.info("Module %s: %d route(s)", module.name, len(manifest.routes))
        return build_commands(module.port, manifest)

    async def get_modules(self) -> None:
        """Poll every configured module's `/url-list` and rebuild `self.commands`.

        Modules are polled concurrently; the new map replaces the old one only once
        complete. Safe to call again (e.g. `/reload`) to pick up route/alias changes.
        """
        polled = await asyncio.gather(*map(self._poll_module, self.custom_config.modules))
        self.commands = merge_module_commands(list(polled))
        logger.info("%d command names/aliases known", len(self.commands))

    async def _send(
        self, channel: discord.abc.Messageable, text: str, files: list[discord.File] | None = None
    ) -> None:
        """Send `text` to `channel`, splitting it into Discord-sized chunks first.

        Args:
            channel: Where to send the message(s).
            text: The text to send; split via `chunk_message` if it's too long.
            files: Attachments to send alongside the first chunk, if any.
        """
        chunks = chunk_message(text)
        if not chunks:
            if files:
                _ = await channel.send(files=files)
            return

        for i, chunk in enumerate(chunks):
            # discord.py's `send` overloads don't accept `files=None` explicitly
            # (only omitting the kwarg entirely, or a real non-empty sequence).
            if i == 0 and files:
                _ = await channel.send(chunk, files=files)
            else:
                _ = await channel.send(chunk)

    async def _send_interaction(self, interaction: discord.Interaction, text: str) -> None:
        """Send `text` as a slash command's response, splitting it into chunks first.

        A slash command interaction's first reply must go through
        `interaction.response.send_message`; further chunks need `interaction.followup.send`.

        Args:
            interaction: The slash command interaction to respond to.
            text: The text to send; split via `chunk_message` if it's too long.
        """
        # An interaction must be answered, so blank text still gets a visible reply.
        chunks = chunk_message(text) or ["(empty response)"]
        _ = await interaction.response.send_message(chunks[0])
        for chunk in chunks[1:]:
            _ = await interaction.followup.send(chunk)

    async def update_activity(self) -> None:
        """Cycle the bot's presence through `bot_params.activities`, hourly.

        Falls back to a `/help` pointer when none are configured (an empty list is
        the out-of-the-box `config.json` value).
        """
        await self.wait_until_ready()

        activities = self.custom_config.bot_params.activities or ["/help for commands"]
        index = 0
        while not self.is_closed():
            await self.change_presence(
                activity=discord.Game(name=activities[index % len(activities)])
            )
            index += 1
            await asyncio.sleep(ACTIVITY_REFRESH_SECONDS)

    @override
    async def setup_hook(self) -> None:
        """Open the HTTP session, discover the modules, and start the presence task.

        Runs once per process (unlike `on_ready`, which fires again on every reconnect).
        """
        self.http_session = aiohttp.ClientSession()
        self.start_time = time.monotonic()
        host_metrics.prime_cpu_load()
        # The hardware probe (cached for `/status`) runs off the loop, alongside the two
        # network calls instead of before them: it can take ~1 s where py-cpuinfo is used.
        hardware = asyncio.ensure_future(asyncio.to_thread(host_metrics.static_hardware_info))
        app_info = asyncio.ensure_future(self.application_info())
        modules = asyncio.ensure_future(self.get_modules())
        try:
            _ = await asyncio.gather(hardware, app_info, modules)
        finally:
            # `gather` leaves the other steps running when one fails: stop them, or module
            # discovery outlives the closed HTTP session and errors at shutdown.
            for step in (hardware, app_info, modules):
                _ = step.cancel()
        self.owner_id = app_info.result().owner.id
        self.bg_task = self.loop.create_task(self.update_activity())

    @override
    async def close(self) -> None:
        """Stop the presence task and close the HTTP session, then disconnect."""
        if self.bg_task is not None:
            _ = self.bg_task.cancel()
        if self.http_session is not None:
            await self.http_session.close()
        await super().close()

    async def _sync_guild(self, guild: discord.Guild) -> None:
        """Publish the slash commands to one guild, once per process.

        A per-guild sync publishes instantly (a global one can take an hour).
        `copy_global_to` comes first: commands registered without `guild=` are global,
        and `tree.sync(guild=...)` only syncs the guild's own set. Syncing is heavily
        rate-limited, hence once per guild, not on every reconnect.

        Args:
            guild: The guild.
        """
        if guild.id in self._synced_guilds:
            return
        self.tree.copy_global_to(guild=guild)
        synced = await self.tree.sync(guild=guild)
        self._synced_guilds.add(guild.id)
        logger.info("Synced %d slash command(s) to %s", len(synced), guild.name)

    async def on_ready(self) -> None:
        """Publish slash commands to every guild not synced yet, and log them."""
        logger.info("Logged on as %s", self.user)
        for guild in self.guilds:
            await self._sync_guild(guild)
            logger.info(
                "%s added to %s by %s at %s", self.user, guild.name, guild.owner, guild.me.joined_at
            )

    async def on_guild_join(self, guild: discord.Guild) -> None:
        """Publish slash commands to a guild that just added the bot.

        Args:
            guild: The new guild.
        """
        await self._sync_guild(guild)

    async def on_message(self, message: discord.Message) -> None:
        """Dispatch an incoming Discord message to the matching command, if any.

        Messages from bots (this one included) are ignored: two bots sharing a prefix
        would otherwise answer each other. Commands and mentions are logged at INFO;
        the rest of the traffic the bot sees only at DEBUG, so it doesn't push useful
        lines out of the rotated logs on a busy server.

        Args:
            message: The incoming message.
        """
        if self.user is None:
            return
        mentioned = message.content.startswith(self.user.mention)
        parsed = parse_command(message.content, self.prefix)
        addressed = parsed is not None or mentioned
        log_message(message, logging.INFO if addressed else logging.DEBUG)
        if message.author.bot:
            return

        if mentioned:
            await self._send(message.channel, message.author.mention)
            return
        if parsed is None:
            return

        name, args = parsed
        command = self.commands.get(name)
        if command is not None:
            await self._dispatch(message.channel, command, args)
        else:
            await self._suggest(message.channel, name)

    async def _dispatch(
        self, channel: discord.abc.Messageable, command: "CommandEntry", args: list[str]
    ) -> None:
        """Run a module command and send its reply, with its attachments.

        Args:
            channel: Where the command was typed.
            command: The command.
            args: The words typed after the command name.
        """
        session = self._session()
        async with channel.typing():
            # Fetched alongside the command (most succeed: no extra round trip), but only
            # sent with a successful reply -- an error plus unrelated images would mislead.
            reply, attachments = await asyncio.gather(
                process_command(session, self.modules_base_route, command, args),
                fetch_attachments(session, self.modules_base_route, command),
            )
            self.commands_run += 1
            files = [
                discord.File(io.BytesIO(content), filename=name)
                for content, name in (attachments if reply.ok else [])
            ]
            await self._send(channel, reply.text, files or None)

    async def _suggest(self, channel: discord.abc.Messageable, name: str) -> None:
        """Suggest close command names for an unknown one; stay silent if none is close.

        Silence matters where other bots share the prefix: their commands are
        "unknown" here and must not get a reply each.

        Args:
            channel: Where the command was typed.
            name: The unknown command name.
        """
        suggestions = suggest_command(name, self.commands)
        if not suggestions:
            return
        guesses = ", ".join(f"`{self.prefix}{suggestion}`" for suggestion in suggestions)
        await self._send(
            channel, f"Unknown command `{self.prefix}{name}` -- did you mean {guesses}?"
        )
