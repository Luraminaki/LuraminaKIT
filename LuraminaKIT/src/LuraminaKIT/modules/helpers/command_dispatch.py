#!/usr/bin/env python3
"""HTTP dispatch logic for calling a discovered command's route.

Kept separate from Discord API glue -- see `LuraminaKIT/HOWTO.md`. Command discovery lives in
`command_discovery.py`, `/help` rendering in `command_help.py`, `/status`
rendering in `status_embed.py`.
"""

import asyncio
import logging
import urllib.parse
from typing import TYPE_CHECKING, NamedTuple

from contractsKIT.envelope import StatusFunction
from LuraminaKIT.modules.helpers import req_mngr

if TYPE_CHECKING:
    import aiohttp

    from contractsKIT.manifest import ParamDescriptor
    from LuraminaKIT.modules.helpers.command_discovery import CommandEntry

logger = logging.getLogger(__name__)


def _match_params(
    query_params: list["ParamDescriptor"], command_params: list[str]
) -> dict[str, str]:
    """Match user-typed words to a command's declared params, positionally.

    The *last* declared param is the exception: it absorbs every remaining word
    (rejoined with single spaces) instead of only the next one.

    Without this, a plain `zip()` silently truncates any free-text param to
    its first word: `!tb1.char Jade Dragon` would send only `query=Jade`,
    quietly dropping "Dragon" -- broken for every multi-word lookup
    (`tb1.char`/`tb1.mon`/`tb1.item`/`tb1.buddy`/`tb1.search`) today, and a
    hard blocker for anything that takes a genuine free-text sentence (e.g.
    a future LLM prompt).

    Args:
        query_params: The command's declared params, in positional order.
        command_params: Words typed by the user after the command name.

    Returns:
        Param name -> matched value. Fewer typed words than params leaves the
        trailing params unset entirely (unchanged from the old behavior) --
        the modulesKIT route's own validation reports that as a real error.
    """
    matched: dict[str, str] = {}
    last_index = len(query_params) - 1

    for index, param in enumerate(query_params):
        if index >= len(command_params):
            break
        if index == last_index:
            matched[param.name] = " ".join(command_params[index:])
        else:
            matched[param.name] = command_params[index]

    return matched


class CommandReply(NamedTuple):
    """What a module command answered.

    Attributes:
        text: The text to send (an error message worded for the user if it failed).
        ok: Whether the module succeeded; a failed command's attachments aren't sent.
    """

    text: str
    ok: bool


async def process_command(
    session: "aiohttp.ClientSession",
    base_route: str,
    command: "CommandEntry",
    command_params: list[str],
) -> CommandReply:
    """Call a discovered command's route, forwarding any user-supplied arguments.

    Args:
        session: Shared `aiohttp.ClientSession` (see `DiscordClient.http_session`).
        base_route: Modules' base URL (scheme + host), e.g. `"http://127.0.0.1"`.
        command: The command to call.
        command_params: Positional arguments typed by the user, matched in order
            against `command.query_params`.

    Returns:
        The command's response, or a fallback error message describing what went
        wrong. Its text is `''` when the module succeeded with no text (`data` empty
        or `None`): `DiscordClient._send` then sends the attachments alone, or nothing.
    """
    api_route: str = f"{base_route}:{command.port}{command.path}"

    if command.query_params and command_params:
        matched = _match_params(command.query_params, command_params)
        if matched:
            api_route = f"{api_route}?{urllib.parse.urlencode(matched)}"

    resp = await req_mngr.request(session, api_route, timeout=command.timeout)

    if resp.status != StatusFunction.SUCCESS:
        logger.error("Module %s: %s", command.name, resp.error)
        help_hint = f" -- see `/help path:{command.name}` for usage."
        text = (
            f"⚠️ `{command.name}` failed: {resp.error}{help_hint}"
            if resp.error
            else f"⚠️ `{command.name}` failed.{help_hint}"
        )
        return CommandReply(text, ok=False)

    return CommandReply("" if resp.data is None else str(resp.data), ok=True)


async def fetch_attachments(
    session: "aiohttp.ClientSession", base_route: str, command: "CommandEntry"
) -> list[tuple[bytes, str]]:
    """Fetch every one of a command's companion attachment files.

    Args:
        session: Shared `aiohttp.ClientSession` (see `DiscordClient.http_session`).
        base_route: Modules' base URL (scheme + host), e.g. `"http://127.0.0.1"`.
        command: The command to fetch attachments for.

    Returns:
        `(content, filename)` for each attachment that fetched successfully. A
        single failed fetch is logged (by `req_mngr.request_bytes`) and skipped
        rather than failing the whole batch.
    """
    module_route = f"{base_route}:{command.port}/api/{command.module_name}"
    fetched = await asyncio.gather(
        *(
            req_mngr.request_bytes(session, f"{module_route}{path}", timeout=command.timeout)
            for path in command.attachment_paths
        )
    )
    return [result for result in fetched if result is not None]
