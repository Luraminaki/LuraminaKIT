"""The bot's Discord event glue: messages, dispatch, slash commands, startup."""

import asyncio
import logging
import threading
from typing import TYPE_CHECKING, final

import pytest
from discord import app_commands

from LuraminaKIT.modules.clients import discord_client
from LuraminaKIT.modules.clients.discord_client import HELP_PATH_DESCRIPTION
from LuraminaKIT.modules.helpers import command_discovery, host_metrics
from LuraminaKIT.modules.helpers.command_dispatch import CommandReply
from tests.luraminakit.fakes import (
    FakeChannel,
    FakeInteraction,
    FakeMessage,
    FakeUser,
    cast_session,
    command_entry,
)

if TYPE_CHECKING:
    from LuraminaKIT.modules.clients.discord_client import DiscordClient
    from LuraminaKIT.modules.helpers.command_discovery import CommandEntry

#: Where `log_message` logs, taken from the module so a rename can't make caplog listen to nothing.
DISCOVERY_LOGGER = command_discovery.logger.name
OWNER_ID = 5
# How long a startup step waits for the others before giving up (a sequential
# `setup_hook` makes the first step time out instead of hanging the test).
STEP_WAIT_SECONDS = 1.0


@final
class FakeAppInfo:
    """`Client.application_info()`'s answer: who owns the bot.

    Attributes:
        owner: The owner.
    """

    def __init__(self) -> None:
        """Make `OWNER_ID` the owner."""
        self.owner: FakeUser = FakeUser(bot=False, user_id=OWNER_ID)


def patch_dispatch(
    monkeypatch: pytest.MonkeyPatch, reply: CommandReply, attachments: list[tuple[bytes, str]]
) -> None:
    """Replace the module calls of `_dispatch` with fixed answers.

    Args:
        monkeypatch: Undoes the replacement after the test.
        reply: What the command answers.
        attachments: What the attachment fetch answers.
    """

    async def process(*_args: object) -> CommandReply:
        """Answer the command.

        Args:
            *_args: Ignored.

        Returns:
            `reply`.
        """
        return reply

    async def fetch(*_args: object) -> list[tuple[bytes, str]]:
        """Answer the attachments.

        Args:
            *_args: Ignored.

        Returns:
            `attachments`.
        """
        return attachments

    monkeypatch.setattr(discord_client, "process_command", process)
    monkeypatch.setattr(discord_client, "fetch_attachments", fetch)


async def dispatch(client: "DiscordClient", command: "CommandEntry") -> FakeChannel:
    """Run `_dispatch` into a fresh channel.

    Args:
        client: The bot.
        command: The command to run.

    Returns:
        The channel, holding what was sent.
    """
    client.http_session = cast_session()
    channel = FakeChannel()
    await client._dispatch(channel, command, [])  # pyright: ignore[reportPrivateUsage, reportArgumentType]  # pylint: disable=protected-access
    return channel


async def test_failed_command_drops_its_attachments(
    client: "DiscordClient", monkeypatch: pytest.MonkeyPatch
) -> None:
    """An error is sent alone: images next to it would read as the command's result."""
    patch_dispatch(monkeypatch, CommandReply("⚠️ failed", ok=False), [(b"png", "chart.png")])

    channel = await dispatch(client, command_entry("tb1.x"))

    assert channel.sent == [("⚠️ failed", None)]


async def test_successful_command_sends_its_attachments_with_the_first_chunk(
    client: "DiscordClient", monkeypatch: pytest.MonkeyPatch
) -> None:
    """Files go with the first chunk of a long reply only, and the command is counted."""
    patch_dispatch(monkeypatch, CommandReply("word " * 600, ok=True), [(b"png", "chart.png")])

    channel = await dispatch(client, command_entry("tb1.x"))

    files = [files for _, files in channel.sent]
    assert len(files) == 2
    assert files[0] is not None
    assert [file.filename for file in files[0]] == ["chart.png"]
    assert files[1] is None
    assert client.commands_run == 1


@pytest.mark.parametrize(
    ("content", "level"),
    [
        ("!tb1.char Z", logging.INFO),
        ("!unknown", logging.INFO),
        ("<@1> hi", logging.INFO),
        ("just chatting", logging.DEBUG),
    ],
)
async def test_commands_and_mentions_are_logged_at_info_the_rest_at_debug(
    connected_client: "DiscordClient",
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    content: str,
    level: int,
) -> None:
    """Chatter on a busy server must not push the commands out of the rotated logs."""
    patch_dispatch(monkeypatch, CommandReply("ok", ok=True), [])
    connected_client.http_session = cast_session()
    caplog.set_level(logging.DEBUG, logger=DISCOVERY_LOGGER)

    await connected_client.on_message(FakeMessage(content))  # pyright: ignore[reportArgumentType]

    assert [(record.levelno, record.getMessage()) for record in caplog.records] == [
        (level, f"/ - someone: {content}")
    ]


async def test_bots_are_logged_then_ignored(
    connected_client: "DiscordClient", caplog: pytest.LogCaptureFixture
) -> None:
    """A bot's command is still logged, but never answered."""
    caplog.set_level(logging.DEBUG, logger=DISCOVERY_LOGGER)
    message = FakeMessage("!tb1.char Z", from_bot=True)

    await connected_client.on_message(message)  # pyright: ignore[reportArgumentType]

    assert [record.levelno for record in caplog.records] == [logging.INFO]
    assert message.channel.sent == []


async def test_mention_gets_a_mention_back(connected_client: "DiscordClient") -> None:
    """Mentioning the bot answers the author's own mention."""
    message = FakeMessage("<@1> are you there?")

    await connected_client.on_message(message)  # pyright: ignore[reportArgumentType]

    assert message.channel.sent == [("<@2>", None)]


@pytest.mark.parametrize("content", ["!tb1.xx", "!anything"])
async def test_no_close_command_means_silence(
    connected_client: "DiscordClient", content: str
) -> None:
    """Below the similarity cutoff, an unknown command gets no reply (other bots' prefix)."""
    message = FakeMessage(content)

    await connected_client.on_message(message)  # pyright: ignore[reportArgumentType]

    assert message.channel.sent == []


async def test_no_command_discovered_yet_never_replies(connected_client: "DiscordClient") -> None:
    """Before discovery finishes, a command gets no reply (and no crash)."""
    connected_client.commands = {}
    message = FakeMessage("!tb1.char Z")

    await connected_client.on_message(message)  # pyright: ignore[reportArgumentType]

    assert message.channel.sent == []


async def run_slash(client: "DiscordClient", name: str, interaction: FakeInteraction) -> None:
    """Run one of the bot's slash commands.

    Args:
        client: The bot.
        name: The slash command.
        interaction: The invocation.
    """
    command = client.tree.get_command(name)
    assert isinstance(command, app_commands.Command)
    await command.callback(interaction)  # pyright: ignore[reportCallIssue, reportArgumentType]


def test_help_path_is_described_to_users(client: "DiscordClient") -> None:
    """`/help`'s `path` shows the `describe()` text in Discord, not the docstring's."""
    command = client.tree.get_command("help")
    assert isinstance(command, app_commands.Command)

    (path,) = command.to_dict(client.tree)["options"]

    assert path["name"] == "path"
    assert path["description"] == HELP_PATH_DESCRIPTION


def test_every_slash_parameter_has_a_description(client: "DiscordClient") -> None:
    """No slash parameter is published with discord.py's "…" placeholder."""
    placeholders = [
        f"/{command.name} {parameter.name}"
        for command in client.tree.get_commands()
        if isinstance(command, app_commands.Command)
        for parameter in command.parameters
        if parameter.description == "\N{HORIZONTAL ELLIPSIS}"
    ]

    assert not placeholders


@pytest.mark.parametrize("owner_id", [OWNER_ID, None])
async def test_reload_is_refused_to_anyone_but_the_owner(
    client: "DiscordClient", owner_id: int | None
) -> None:
    """Someone else, or anyone before the owner is known, gets a private refusal."""
    client.owner_id = owner_id
    interaction = FakeInteraction(user_id=OWNER_ID + 1)

    await run_slash(client, "reload", interaction)

    assert interaction.response.messages == [("Only the bot owner can run this.", True)]
    assert not interaction.response.deferred


async def test_reload_by_the_owner_polls_the_modules_again(
    client: "DiscordClient", monkeypatch: pytest.MonkeyPatch
) -> None:
    """The owner's `/reload` acknowledges first, re-polls, then says how many names it knows."""

    async def discover() -> None:
        """Discover two names of one command."""
        client.commands = {"tb1.r": command_entry("tb1.utils.roll")} | {
            "tb1.utils.roll": command_entry("tb1.utils.roll")
        }

    monkeypatch.setattr(client, "get_modules", discover)
    client.owner_id = OWNER_ID
    interaction = FakeInteraction(user_id=OWNER_ID)

    await run_slash(client, "reload", interaction)

    assert interaction.response.deferred
    assert interaction.followup.sent == ["Reloaded -- 2 command names/aliases known."]


@pytest.mark.parametrize(
    ("text", "first", "followups"),
    [("", "(empty response)", 0), ("   ", "(empty response)", 0), ("word " * 600, None, 1)],
)
async def test_send_interaction_always_answers_and_chunks(
    client: "DiscordClient", text: str, first: str | None, followups: int
) -> None:
    """A blank reply still answers; a long one continues in follow-ups."""
    interaction = FakeInteraction()

    await client._send_interaction(interaction, text)  # pyright: ignore[reportPrivateUsage, reportArgumentType]  # pylint: disable=protected-access

    assert len(interaction.response.messages) == 1
    content, _ = interaction.response.messages[0]
    assert content is not None
    if first is not None:
        assert content == first
    else:
        assert len(content) <= 2000
    assert len(interaction.followup.sent) == followups


async def test_setup_hook_runs_its_three_slow_steps_concurrently(
    client: "DiscordClient", monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hardware probe, owner lookup and module discovery overlap instead of queueing.

    Each step waits for the other two to have started: run one after the other, the
    first one times out (and the test fails) instead of the bot starting ~1 s later.
    """
    started = {step: threading.Event() for step in ("hardware", "owner", "modules")}
    met: dict[str, bool] = {}

    def wait_for_the_others(step: str) -> None:
        """Mark one step started, then wait for the two others.

        Args:
            step: The step.
        """
        started[step].set()
        met[step] = all(
            event.wait(STEP_WAIT_SECONDS) for name, event in started.items() if name != step
        )

    async def application_info() -> FakeAppInfo:
        """Look the owner up, alongside the other steps.

        Returns:
            The application info.
        """
        await asyncio.to_thread(wait_for_the_others, "owner")
        return FakeAppInfo()

    async def get_modules() -> None:
        """Discover the modules, alongside the other steps."""
        await asyncio.to_thread(wait_for_the_others, "modules")

    async def update_activity() -> None:
        """Do nothing: the presence loop needs a gateway connection."""

    monkeypatch.setattr(
        host_metrics, "static_hardware_info", lambda: wait_for_the_others("hardware")
    )
    monkeypatch.setattr(client, "application_info", application_info)
    monkeypatch.setattr(client, "get_modules", get_modules)
    monkeypatch.setattr(client, "update_activity", update_activity)
    monkeypatch.setattr(client, "loop", asyncio.get_running_loop())  # set by `login` normally

    try:
        async with asyncio.timeout(5 * STEP_WAIT_SECONDS):
            await client.setup_hook()
    finally:  # the session is opened first: close it even if a step failed
        await client.close()

    assert met == {"hardware": True, "owner": True, "modules": True}
    assert client.owner_id == OWNER_ID


async def test_setup_hook_failure_stops_the_other_steps(
    client: "DiscordClient", monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed owner lookup cancels module discovery instead of leaving it running."""
    discovering = asyncio.Event()
    cancelled: list[bool] = []

    async def application_info() -> FakeAppInfo:
        """Fail once discovery is under way (a Discord HTTP error, say).

        Returns:
            Never.

        Raises:
            RuntimeError: Always.
        """
        _ = await discovering.wait()
        raise RuntimeError("owner lookup failed")

    async def get_modules() -> None:
        """Discover forever, recording whether it got cancelled."""
        discovering.set()
        try:
            _ = await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    monkeypatch.setattr(host_metrics, "static_hardware_info", lambda: None)
    monkeypatch.setattr(client, "application_info", application_info)
    monkeypatch.setattr(client, "get_modules", get_modules)

    try:
        with pytest.raises(RuntimeError, match="owner lookup failed"):
            async with asyncio.timeout(5 * STEP_WAIT_SECONDS):
                await client.setup_hook()
        await asyncio.sleep(0)  # let the cancellation reach `get_modules`
    finally:
        await client.close()

    assert cancelled == [True]
