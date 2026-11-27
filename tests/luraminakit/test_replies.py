"""What the bot sends back: module results, empty replies, attachments, settings."""

import io
from typing import TYPE_CHECKING

import discord
import pydantic
import pytest

from contractsKIT.envelope import StandardResponse
from LuraminaKIT.modules.helpers import command_dispatch, req_mngr
from LuraminaKIT.modules.helpers.settings import BotParams
from tests.luraminakit.fakes import FakeChannel, FakeMessage, cast_session, command_entry

if TYPE_CHECKING:
    from LuraminaKIT.modules.clients.discord_client import DiscordClient


async def test_success_without_data_is_an_empty_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    """A module answering `ok(None)` gives an empty reply, never the text "None"."""

    async def answer_none(*_args: object, **_kwargs: object) -> StandardResponse[str]:
        """Answer a success without data.

        Args:
            *_args: Ignored.
            **_kwargs: Ignored.

        Returns:
            The response.
        """
        return StandardResponse[str].model_validate({"status": "SUCCESS", "data": None})

    monkeypatch.setattr(req_mngr, "request", answer_none)

    reply = await command_dispatch.process_command(
        session=cast_session(),
        base_route="http://127.0.0.1",
        command=command_entry("demo", module_name="demo"),
        command_params=[],
    )

    assert reply == command_dispatch.CommandReply("", ok=True)


async def test_empty_reply_sends_attachments_alone(client: "DiscordClient") -> None:
    """With no text, attachments still go out, in a single message."""
    channel = FakeChannel()
    files = [discord.File(io.BytesIO(b"png"), filename="chart.png")]

    await client._send(channel, "", files=files)  # pyright: ignore[reportPrivateUsage, reportArgumentType]  # pylint: disable=protected-access

    assert channel.sent == [(None, files)]


async def test_empty_reply_without_attachment_sends_nothing(client: "DiscordClient") -> None:
    """No text and no attachment: nothing is sent (Discord would reject it)."""
    channel = FakeChannel()

    await client._send(channel, "  ")  # pyright: ignore[reportPrivateUsage, reportArgumentType]  # pylint: disable=protected-access

    assert channel.sent == []


def test_command_prefix_cannot_be_empty() -> None:
    """An empty prefix would make every message a command: the config is refused."""
    assert BotParams().cmd_prefix == "!"
    with pytest.raises(pydantic.ValidationError):
        _ = BotParams(cmd_prefix="")


@pytest.mark.parametrize(
    ("content", "replies"),
    [
        ("!tb1.chr", ["Unknown command `!tb1.chr` -- did you mean `!tb1.char`?"]),
        ("!play some music", []),  # another bot's command: no close match, no reply
    ],
)
async def test_unknown_command_gets_a_reply_only_when_one_is_close(
    connected_client: "DiscordClient", content: str, replies: list[str]
) -> None:
    """A typo gets a suggestion; a command meant for another bot gets silence."""
    message = FakeMessage(content)

    await connected_client.on_message(message)  # pyright: ignore[reportArgumentType]

    assert [text for text, _ in message.channel.sent] == replies


async def test_messages_from_bots_are_ignored(connected_client: "DiscordClient") -> None:
    """Another bot's message never gets a reply, even a near-miss command."""
    message = FakeMessage("!tb1.chr", from_bot=True)

    await connected_client.on_message(message)  # pyright: ignore[reportArgumentType]

    assert message.channel.sent == []
