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


@pytest.fixture
def client() -> DiscordClient:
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

    await client._send(channel, "", files=files)  # pyright: ignore[reportPrivateUsage, reportArgumentType]

    assert channel.sent == [(None, files)]


async def test_empty_reply_without_attachment_sends_nothing(client: DiscordClient) -> None:
    """No text and no attachment: nothing is sent (Discord would reject it)."""
    channel = FakeChannel()

    await client._send(channel, "  ")  # pyright: ignore[reportPrivateUsage, reportArgumentType]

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
