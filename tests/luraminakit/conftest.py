"""Fixtures of the LuraminaKIT tests: a bot client that never connects to Discord."""

import discord
import pytest

from LuraminaKIT.modules.clients.discord_client import DiscordClient
from LuraminaKIT.modules.helpers.settings import Settings
from tests.luraminakit.fakes import BOT_USER_ID, FakeUser, command_entry, command_map


@pytest.fixture(name="client")
def fixture_client() -> DiscordClient:
    """Build a bot client that never connects.

    Returns:
        The client.
    """
    return DiscordClient(intents=discord.Intents.none(), custom_config=Settings())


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
    bot_user = FakeUser(bot=True, user_id=BOT_USER_ID)
    monkeypatch.setattr(DiscordClient, "user", property(lambda _self: bot_user))
    client.commands = command_map(command_entry("tb1.char"))
    return client
