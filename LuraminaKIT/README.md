# LURAMINAKIT

Trying to make a fun Discord bot...

It's still a "work in progress" as of now... And there is a lot of room for improvement.

LuraminaKIT is the Discord-facing half of this repository. It doesn't implement commands itself — once at startup (`setup_hook`) and again on every `/reload`, it polls every module listed in its `config.json` at that module's `/url-list` route (all modules concurrently; an unreachable module or an invalid manifest is logged and skipped, without stopping the others) (see [modulesKIT](../modulesKIT) and the shared [`contractsKIT`](../contractsKIT) contract), builds a command table from what each module advertises, and proxies matching Discord messages to the right module over HTTP.

## HOW IT WORKS

Two independent command surfaces exist side by side:

- **`!`-prefixed module commands** (`config.json`'s `bot_params.cmd_prefix`, default `"!"`) — e.g. `!quote` looks up a command named `quote` discovered from a module. Any text typed after the command name is forwarded as positional arguments to the module's route, matched in order against the query parameters that module advertised. This is the *only* interface a modulesKIT module ever needs to implement — see [modulesKIT](../modulesKIT) and the shared [`contractsKIT`](../contractsKIT) contract.
- **Slash commands** — `/help`, `/status`, `/reload` are LuraminaKIT's own built-in utility commands, registered directly on a `discord.app_commands.CommandTree` in `discord_client.py` (`_register_slash_commands`) and published to each guild once per process: on `on_ready` for the guilds the bot is already in, and on `on_guild_join` for a guild that adds it later. They exist entirely outside the module-discovery/HTTP-proxy mechanism above: a modulesKIT module cannot register one and doesn't need to for anything built so far. The reason is architectural, not a missing feature — a slash command needs a live connection to Discord's own gateway to respond to, and only this process (LuraminaKIT itself) ever holds one; a modulesKIT service is a plain stateless HTTP microservice with no Discord connection of its own. `/reload` additionally checks the caller against the bot application's owner (fetched once via `application_info()` in `setup_hook`) before running, and acknowledges right away ("thinking...") so a slow module can't make it miss Discord's 3-second deadline.

Other things worth knowing:

- `@<bot>` (a plain mention) gets a simple mention back.
- Messages from bots (this one included) are ignored, so two bots sharing a prefix never answer each other.
- Commands and mentions are logged at `INFO`; the rest of the chat the bot sees only at `DEBUG` (`LOG_LEVEL=DEBUG`), so a busy server doesn't push useful lines out of the rotated logs.
- An unknown `!command` gets a "did you mean ...?" reply only when a close match exists; otherwise the bot stays silent (it's probably another bot's command).
- Failures are worded for users: a wrong argument names the parameter and the problem, a slow module says how long it was given (5 s by default, more for routes that advertise their own `timeout`, like `llm.chat`), an unreachable one says so. A failed command's attachments are not sent.
- Modules are matched to LuraminaKIT via the `modules` list in `config.json` (`name`/`port`/`prefix` must match the corresponding modulesKIT `config.json` entry).
- Every outgoing message is split to fit Discord's 2000-character limit before sending (`modules/helpers/message_chunking.py`), using markdown-aware boundaries (headers, code fences, lists) rather than a blind character slice — useful since responses can come from modules whose output length varies a lot (e.g. the `llm` module). A code block cut across two messages is closed at the end of the first and reopened, with its language tag, in the next.
- A single shared `aiohttp.ClientSession` (`DiscordClient.http_session`) is used for every HTTP call to every module for the process's whole life, rather than opening a new one per request.
- Only one LuraminaKIT process can hold the same Discord token at a time — an OS file lock on `logs/luraminakit.lock` (`modules/helpers/singleton_lock.py`) makes a second instance abort loudly on startup instead of both silently receiving and double-handling every Discord message. The OS releases the lock when the process ends, however it ends, so there is never a stale lock to delete by hand.

The parsing/discovery/dispatch/logging logic for the `!`-prefixed path lives in a handful of `modules/helpers/command_*.py` files (`command_discovery.py`, `command_dispatch.py`, `command_help.py`), plus `status_embed.py` for `/status`'s own reply -- all kept separate from `modules/clients/discord_client.py`, which wires Discord's event hooks (both the message-based and slash-command ones) to that logic and performs the actual Discord API calls.

## INSTALLATION

See [`INSTALL.md`](INSTALL.md) for step-by-step setup instructions (Windows, Debian/Ubuntu, Arch Linux).

## CONFIGURATION

Configuration is split across two sources, merged at startup (`modules/helpers/settings.py`):

- **`config.json`** — bot behavior (`bot_params`) and the modules to poll (`modules`). Not a secret, safe to commit. See [`INSTALL.md`](INSTALL.md#5-configure) for every key.
- **`.env`** — the Discord bot token, kept out of `config.json` on purpose. Copy the template and fill it in:
  ```bash
  cp .env.example .env
  ```
  then edit `.env` and set `DISCORD_TOKEN=<your token>`. `.env` is gitignored; `.env.example` (empty, committed) documents what's expected. If `.env` is missing, a warning is logged and the token falls back to empty — the bot will start but fail to log in to Discord.

## RUNNING

With the shared venv active, and at least one modulesKIT module already running:

```bash
python main.py
```

The launcher resolves `config.json`, `.env`, and `logs/` relative to its own location (not your current directory). Pass `-c /path/to/other-config.json` to use a different config file. `LOG_LEVEL` (default `INFO`) and `LOG_TO_CONSOLE=0` tune logging, see the root [`INSTALL.md`](../INSTALL.md#6-run).

## CONTRIBUTING

See [`HOWTO.md`](HOWTO.md) for how the code is organized, how to add a new secret, and how to test dispatch logic without a live Discord connection.

## VERSIONS

Current version: **0.2.0** (see `pyproject.toml`). Release notes for the whole monorepo are in the root [`CHANGELOG.md`](../CHANGELOG.md).

## TABLE OF CONTENT

<!-- TOC -->

- [LURAMINAKIT](#luraminakit)
  - [HOW IT WORKS](#how-it-works)
  - [INSTALLATION](#installation)
  - [CONFIGURATION](#configuration)
  - [RUNNING](#running)
  - [CONTRIBUTING](#contributing)
  - [VERSIONS](#versions)
  - [TABLE OF CONTENT](#table-of-content)

<!-- /TOC -->
