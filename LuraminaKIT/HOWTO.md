# How to contribute to LuraminaKIT

If you just want to **add a new modulesKIT module**, you don't need to change anything here — see [`modulesKIT/HOWTO.md`](../modulesKIT/HOWTO.md) and add an entry to `LuraminaKIT/config.json`'s `modules` list. This file is for changing the bot's own behavior.

If you haven't set up the project yet, see [`INSTALL.md`](INSTALL.md) first.

## Where the logic lives

`modules/clients/discord_client.py` is deliberately thin — it wires Discord's event hooks to logic that lives elsewhere, and performs the actual Discord API calls (typing indicator, sending messages):

- **`modules/helpers/command_discovery.py`** — parsing (`parse_command`), discovery bookkeeping (`CommandEntry`, `build_commands`, and `merge_module_commands`, which keeps the first module claiming a name and logs the collision). The one file with any `discord.Message` coupling at all, and only in `log_message`, which just reads from a `discord.Message`.
- **`modules/helpers/command_dispatch.py`** — calling a module's route (`process_command`, `fetch_attachments`), matching typed words to a command's declared params (`_match_params`).
- **`modules/helpers/command_help.py`** — typo suggestions (`suggest_command`) and the `/help` reply builder (`build_help_text`).

  `build_help_text` is a **drill-down tree view**, not a flat list — it's built by splitting each command's dotted name on `.`, not by which module advertised it. `/help` alone shows only the first segment of every command (e.g. `tb1`, `quote`); `/help path:tb1` shows tb1's own next segment folded into categories (`tb1.utils`, `tb1.kino`, ...) plus the commands directly under it (`tb1.char`, `tb1.search`, ...); `/help path:tb1.kino` lists tb1.kino's actual commands; a full command name or alias (`/help path:tb1.r`) shows that command's usage card. This is what keeps the top-level listing from growing forever as a module adds more commands — a module with dozens of commands should namespace them with dots (`tb1.kino.bahamut`, not `tb1kinobahamut`) to get this for free. `GenericViews.add_route` (modulesKIT) enforces, at module startup, that a dotted command name/alias starts with its own module's name, so one module's commands can never show up filed under another's in the tree.
- **`modules/helpers/status_embed.py`** — the `/status` reply builder (`build_status_embed`), turning bot metrics and one `HostSnapshot` (see `host_metrics.py`, read in a worker thread so sensors never block the event loop) into a `discord.Embed`. Independent of everything above it — it constructs a plain `discord.Embed` data object, which needs no live connection, and doesn't touch `CommandEntry` at all.
- **`modules/clients/discord_client.py`**, `_register_slash_commands` — where `/help`/`/status`/`/reload` themselves are defined and registered on `self.tree`. This lives here, not in one of the helper files above, because `discord.app_commands` requires binding to a live `discord.Client`/`CommandTree` instance — unlike everything else described above, it can't be exercised without a real (or heavily mocked) Discord connection. If you're adding a 4th slash command, this is where it goes; if you're adding a module command, you don't touch this file at all (see [`modulesKIT/HOWTO.md`](../modulesKIT/HOWTO.md)).
- **`modules/helpers/message_chunking.py`** — `chunk_message`, splits any outgoing text to fit Discord's 2000-character limit at markdown-aware boundaries. `DiscordClient._send()`/`_send_interaction()` route *every* outgoing message (prefix or slash) through it, so you don't need to think about message length when adding a new reply — just return the full text.
- **`modules/helpers/settings.py`** — `Settings` (pydantic), `.env` + `config.json` loading/merging.
- **`modules/helpers/req_mngr.py`** — the HTTP client used to call modulesKIT routes, parses responses into `StandardResponse`. Every failure comes back as a failed `StandardResponse` whose error is readable by users as is: a wrong argument names the parameter (from FastAPI's 422 details), a timeout says how long the module was given, an unreachable module says so. Every function takes a shared `aiohttp.ClientSession` as its first argument (`DiscordClient.http_session`, opened once in `setup_hook`) rather than opening its own per call.
- **`modules/helpers/singleton_lock.py`** — `SingleInstanceLock`, an OS file lock (`flock` on POSIX, `msvcrt.locking` on Windows) on `logs/luraminakit.lock`, so a second LuraminaKIT process (same token) aborts loudly instead of silently double-handling every Discord message. The OS releases it when the process ends, even on a crash; the PID written in the file is informative only. Wired into `main.py`'s `__main__` block, not something module/command code needs to touch.

**Rule of thumb**: if what you're adding doesn't need a `discord.Message`/`Client`/`channel`/`Interaction` object, it belongs in one of the `modules/helpers/command_*.py`/`status_embed.py` files above (or a new helper module next to them, if it's a genuinely separate concern), not in `discord_client.py`. Keeping Discord API calls confined to `discord_client.py` is what makes the dispatch logic testable without a live gateway connection (see below) -- slash commands are the one exception, since `app_commands` itself demands that coupling.

## Adding a new secret

Follow the pattern already set up for the Discord token in `settings.py`:

1. Add a field to `Settings` (e.g. `some_api_key: str = ''`) — pydantic-settings matches it to an environment variable of the same name, case-insensitively (`SOME_API_KEY`).
2. Add `SOME_API_KEY=` to `.env.example` (committed, empty) and your own `.env` (gitignored, real value).
3. Never add it to `config.json` — that file is meant to be safe to commit.

## Testing without a live Discord connection

Unit tests for the helpers live in the root `tests/luraminakit/` (see the root [`HOWTO.md`](../HOWTO.md#checks)). To exercise the real client end to end against a running module, construct `DiscordClient` without ever calling `run()`/`start()` — that's what connects to Discord, so nothing here does. Four things to know:

- `DiscordClient(...)` takes keyword arguments only: `intents=` (a real `discord.Intents`) and `custom_config=` (a `Settings`). Build it inside a running event loop.
- `get_modules()` and dispatch use the shared `client.http_session`, normally opened by `setup_hook` (which also contacts Discord). Set it yourself, or they raise `RuntimeError`.
- `on_message` ignores messages whose `author.bot` is true, and does nothing while `client.user` is `None` (it's a read-only property of `discord.Client`, filled in on login) — so override it on a throwaway subclass and set `author.bot = False`.
- An unknown command only gets a reply when a close match exists.

Start a module first (e.g. `python modulesKIT/main_anyquotes.py &`), then run from the repo root:

```python
import asyncio
from unittest.mock import MagicMock

import aiohttp
import discord

from LuraminaKIT.modules.clients.discord_client import DiscordClient
from LuraminaKIT.modules.helpers.settings import ModuleEntry, Settings


class TestClient(DiscordClient):
    @property
    def user(self):
        return MagicMock(mention="<@BOT_ID>")


class _AsyncCtx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


def fake_message(content, sent):
    message = MagicMock()
    message.guild = None
    message.attachments = []
    message.content = content
    message.author.name = "tester"
    message.author.bot = False  # messages from bots are ignored
    message.channel.typing = lambda: _AsyncCtx()

    async def fake_send(text=None, **kwargs):
        sent.append(text)

    message.channel.send = fake_send
    return message


async def main():
    # Built inside the running loop; nothing connects to Discord (no `run`/`start`).
    client = TestClient(
        intents=discord.Intents.default(),
        custom_config=Settings(
            bot_params={
                "cmd_prefix": "!",
                "modules_base_route": "http://127.0.0.1",
                "modules_api_routes": "/url-list",
            },
            modules=[ModuleEntry(name="anyquotes", port=8001, prefix="/api/anyquotes")],
        ),
    )
    # setup_hook (not run here) normally opens the shared session.
    async with aiohttp.ClientSession() as session:
        client.http_session = session
        await client.get_modules()  # hits a real running modulesKIT module over HTTP
        print(sorted(client.commands))

        sent = []
        await client.on_message(fake_message("!quote", sent))  # the route's advertised name
        await client.on_message(fake_message("!quot", sent))  # close match: "did you mean"
        await client.on_message(fake_message("!zzz", sent))  # no close match: silent
        print(sent)


asyncio.run(main())
```

It prints `['quote']`, then two replies: a rendered quote, and ``Unknown command `!quot` -- did you mean `!quote`?`` (`!zzz` gets none). Stop the module afterwards (`kill %1`, or `kill <PID>`).

This exercises the real `get_modules()`/`on_message()`/`_send()` code path — including chunking, if the response is long — against a real modulesKIT service, with nothing about Discord itself faked except the logged-in user and the incoming message.

This pattern is for the `!`-prefixed path specifically. `/help`/`/status`/`/reload` go through `discord.Interaction` instead of `discord.Message`, which isn't something you construct by hand the same way — verifying a slash command change means an actual restart against a real Discord connection (see the root `HOWTO.md`'s "before committing" checklist).

## Style

Same conventions as the rest of the repo — see the root [`HOWTO.md`](../HOWTO.md).

## Committing

```
feat(LuraminaKIT): <description>
fix(LuraminaKIT): <description>
```
