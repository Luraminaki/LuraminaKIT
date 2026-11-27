"""Reading commands from messages and discovering them from the modules."""

from typing import TYPE_CHECKING

import discord
import pytest

from contractsKIT.envelope import StandardResponse
from contractsKIT.manifest import ModuleManifest, RouteDescriptor
from LuraminaKIT.modules.clients.discord_client import DiscordClient
from LuraminaKIT.modules.helpers import req_mngr
from LuraminaKIT.modules.helpers.command_discovery import (
    build_commands,
    merge_module_commands,
    parse_command,
)
from LuraminaKIT.modules.helpers.settings import ModuleEntry, Settings

if TYPE_CHECKING:
    import aiohttp


def manifest(module: str, *names: str) -> ModuleManifest:
    """Build a module manifest with one route per name.

    Args:
        module: Module name.
        *names: Route names.

    Returns:
        The manifest.
    """
    routes = [RouteDescriptor(path=f"/{name}", name=name) for name in names]
    return ModuleManifest(module_name=module, routes=routes)


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("!tb1.char Jade Dragon", ("tb1.char", ["Jade", "Dragon"])),
        ("!TB1.Char z", ("tb1.char", ["z"])),
        ("!tb1.char\nZ", ("tb1.char", ["Z"])),
        ("!quote", ("quote", [])),
        ("!", None),
        ("!!!", None),
        ("! quote", None),
        ("quote", None),
        ("", None),
    ],
)
def test_parse_command(content: str, expected: "tuple[str, list[str]] | None") -> None:
    """A command is the prefix glued to a name; any whitespace separates arguments."""
    assert parse_command(content, "!") == expected


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("??tb1.char z", ("tb1.char", ["z"])),
        ("??TB1.CHÁR Λ", ("tb1.chár", ["Λ"])),  # non-ASCII name lowercased, args untouched
        ("?tb1.char", None),  # half the prefix
        ("????", None),
    ],
)
def test_parse_command_with_a_multi_character_prefix(
    content: str, expected: "tuple[str, list[str]] | None"
) -> None:
    """The configurable prefix may be longer than one character."""
    assert parse_command(content, "??") == expected


def test_first_module_keeps_a_contested_name() -> None:
    """Two modules claiming one name: the first in configuration order keeps it."""
    first = build_commands(8001, manifest("alpha", "shared", "a_only"))
    second = build_commands(8002, manifest("beta", "shared", "b_only"))

    merged = merge_module_commands([first, second])

    assert merged["shared"].module_name == "alpha"
    assert set(merged) == {"shared", "a_only", "b_only"}


async def test_broken_module_does_not_block_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unreachable module and an invalid manifest are skipped; the rest loads."""
    answers = {
        8001: StandardResponse[object].ok(manifest("alpha", "a").model_dump()),
        8002: StandardResponse[object].fail("module unreachable (ClientConnectorError)"),
        8003: StandardResponse[object].ok({"not": "a manifest"}),
        8004: StandardResponse[object].ok(manifest("delta", "d").model_dump()),
    }

    async def answer(_session: "aiohttp.ClientSession", route: str) -> StandardResponse[object]:
        """Answer as the module on the route's port would.

        Args:
            _session: Unused HTTP session.
            route: The polled URL.

        Returns:
            The canned answer of that port.
        """
        port = int(route.rsplit(":", 1)[1].split("/", 1)[0])
        return answers[port]

    monkeypatch.setattr(req_mngr, "request", answer)
    modules = [ModuleEntry(name=f"m{port}", port=port, prefix="/api") for port in answers]
    client = DiscordClient(intents=discord.Intents.none(), custom_config=Settings(modules=modules))
    client.http_session = object()  # pyright: ignore[reportAttributeAccessIssue]

    await client.get_modules()

    assert set(client.commands) == {"a", "d"}
