"""What the bot sends back: module results, empty replies, attachments, settings."""

import io
from typing import TYPE_CHECKING

import discord
import pydantic
import pytest

from contractsKIT import StandardResponse
from LuraminaKIT.modules.clients.discord_client import DiscordClient
from LuraminaKIT.modules.helpers import command_dispatch, req_mngr
from LuraminaKIT.modules.helpers.command_discovery import CommandEntry
from LuraminaKIT.modules.helpers.settings import BotParams, Settings

if TYPE_CHECKING:
    import aiohttp


class FakeChannel:
    """Records what the bot sends instead of calling Discord."""

    def __init__(self) -> None:
        """Start with nothing sent."""
        self.sent: list[tuple[str | None, list[discord.File] | None]] = []

    async def send(
        self, content: str | None = None, *, files: list[discord.File] | None = None
    ) -> None:
        """Record one message.

        Args:
            content: Message text.
            files: Attachments.
        """
        self.sent.append((content, files))


@pytest.fixture(name="client")
def fixture_client() -> DiscordClient:
    """Build a bot client that never connects.

    Returns:
        The client.
    """
    return DiscordClient(intents=discord.Intents.none(), custom_config=Settings())


async def test_success_without_data_is_an_empty_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    """A module answering `ok(None)` gives an empty reply, never the text "None"."""

    async def answer_none(*_args: object, **_kwargs: object) -> StandardResponse[str]:
        return StandardResponse[str].model_validate({"status": "SUCCESS", "data": None})

    monkeypatch.setattr(req_mngr, "request", answer_none)
    command = CommandEntry(
        name="demo",
        port=8000,
        path="/api/demo/run",
        module_name="demo",
        module_description="",
        category_help={},
    )

    reply = await command_dispatch.process_command(
        session=cast_session(), base_route="http://127.0.0.1", command=command, command_params=[]
    )

    assert reply == ""


async def test_empty_reply_sends_attachments_alone(client: DiscordClient) -> None:
    """With no text, attachments still go out, in a single message."""
    channel = FakeChannel()
    files = [discord.File(io.BytesIO(b"png"), filename="chart.png")]

    await client._send(channel, "", files=files)  # pyright: ignore[reportPrivateUsage, reportArgumentType]  # pylint: disable=protected-access

    assert channel.sent == [(None, files)]


async def test_empty_reply_without_attachment_sends_nothing(client: DiscordClient) -> None:
    """No text and no attachment: nothing is sent (Discord would reject it)."""
    channel = FakeChannel()

    await client._send(channel, "  ")  # pyright: ignore[reportPrivateUsage, reportArgumentType]  # pylint: disable=protected-access

    assert channel.sent == []


def test_command_prefix_cannot_be_empty() -> None:
    """An empty prefix would make every message a command: the config is refused."""
    assert BotParams().cmd_prefix == "!"
    with pytest.raises(pydantic.ValidationError):
        _ = BotParams(cmd_prefix="")


def cast_session() -> "aiohttp.ClientSession":
    """Stand in for the HTTP session, unused once `req_mngr.request` is replaced.

    Returns:
        A placeholder typed as a session.
    """
    return object()  # pyright: ignore[reportReturnType]


class FakeUser:
    """A message author.

    Attributes:
        bot: Whether the author is a bot.
        mention: How to mention them.
    """

    def __init__(self, *, bot: bool) -> None:
        """Create an author.

        Args:
            bot: Whether the author is a bot.
        """
        self.bot: bool = bot
        self.mention: str = "<@1>"
        self.name: str = "someone"


class FakeMessage:
    """An incoming message, sent to a `FakeChannel`."""

    def __init__(self, content: str, *, from_bot: bool = False) -> None:
        """Create a message.

        Args:
            content: Message text.
            from_bot: Whether a bot wrote it.
        """
        self.content: str = content
        self.author: FakeUser = FakeUser(bot=from_bot)
        self.channel: FakeChannel = FakeChannel()
        self.guild: None = None
        self.attachments: list[object] = []


@pytest.fixture(name="connected_client")
def fixture_connected_client(
    client: DiscordClient, monkeypatch: pytest.MonkeyPatch
) -> DiscordClient:
    """Make the client look logged in, with one known command.

    Args:
        client: The client.
        monkeypatch: Gives it a user.

    Returns:
        The client.
    """
    monkeypatch.setattr(DiscordClient, "user", property(lambda _self: FakeUser(bot=True)))
    client.commands = {
        "tb1.char": CommandEntry(
            name="tb1.char",
            port=8002,
            path="/api/tb1/char",
            module_name="tb1",
            module_description="",
            category_help={},
        )
    }
    return client


@pytest.mark.parametrize(
    ("content", "replies"),
    [
        ("!tb1.chr", ["Unknown command `!tb1.chr` -- did you mean `!tb1.char`?"]),
        ("!play some music", []),  # another bot's command: no close match, no reply
    ],
)
async def test_unknown_command_gets_a_reply_only_when_one_is_close(
    connected_client: DiscordClient, content: str, replies: list[str]
) -> None:
    """A typo gets a suggestion; a command meant for another bot gets silence."""
    message = FakeMessage(content)

    await connected_client.on_message(message)  # pyright: ignore[reportArgumentType]

    assert [text for text, _ in message.channel.sent] == replies


async def test_messages_from_bots_are_ignored(connected_client: DiscordClient) -> None:
    """Another bot's message never gets a reply, even a near-miss command."""
    message = FakeMessage("!tb1.chr", from_bot=True)

    await connected_client.on_message(message)  # pyright: ignore[reportArgumentType]

    assert message.channel.sent == []
