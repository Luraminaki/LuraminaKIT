# Changelog

All notable changes to this monorepo are listed here, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). The three packages version
independently, so each release heading lists the version of each one (their
`pyproject.toml` files are the reference); bullets name the package they concern.

## 2026-11-27 — contractsKIT 0.2.0, modulesKIT 0.1.1, LuraminaKIT 0.2.1

### Added

- Convention tests enforcing the code rules on every run: complete Google docstrings and
  imports from the defining module, no string retyping a first-party module or logger name
  (`tests/test_conventions.py`), no dead code
  (`tests/test_unused.py`), no duplicated logic or pure forwarders
  (`tests/test_duplication.py`), radon complexity grade B at most
  (`tests/test_complexity.py`), and modules of 500 lines at most.
- Regression tests for every fix below, and wider coverage of the bot's events, `/help`,
  `/status`, settings, `run.py` and the tb1/llm modules: 127 -> 308 tests with the fixes,
  672 with the convention tests (about 2.5 s); coverage 63% -> 88% (lines and branches).
  The tests use only loopback servers and never reach Discord.
- Developer tooling: `httpx2` is declared in the `dev` dependency group. FastAPI's
  `TestClient`, which the module tests use, runs on it; it was only installed as a
  dependency of langsmith.

### Changed

- modulesKIT, LuraminaKIT: contractsKIT names are imported from their defining modules
  (`contractsKIT.envelope`, `contractsKIT.manifest`...); the package-level re-exports stay
  for outside users.
- LuraminaKIT: only commands and mentions are logged at `INFO`; the rest of the chat the
  bot sees is logged at `DEBUG` (`LOG_LEVEL=DEBUG` to see it), so it no longer pushes
  useful lines out of the rotated logs on a busy server. Messages from bots are logged
  the same way, then ignored.
- LuraminaKIT: `/status` reads the CPU model from `/proc/cpuinfo` on Linux, with
  py-cpuinfo only as the fallback, so startup no longer waits about 1 s for the probe.
  Hardware info, application info and the module list are now fetched concurrently at
  startup.
- modulesKIT: tb1 pact rolls (`!tb1.utils.roll`) no longer rebuild the unit pool on every
  roll.
- LuraminaKIT: `/help`'s `path` parameter is described in Discord ("Command or category to
  open, e.g. tb1 or tb1.item. Empty: everything.") instead of showing "…". It appears
  once the bot restarts and republishes its slash commands.

### Fixed

- modulesKIT: the six tb1 item cards named like an item category (Attributes, Recode DNA,
  SS Class, Species, Weapons, Z Class) can be looked up: `!tb1.item Species` now shows the
  Species item. The six category listings of the same names are no longer shown, and
  the `!tb1.item` usage hint no longer offers them (each card was unreachable before; a
  listing only repeats item names).
- modulesKIT: `!tb1.recode` with a huge ID replies "No recode pair with ID ..." (the ID
  cut to its first 12 digits) instead of failing with an internal server error; a blank
  ID gives the list, and only ASCII digits are accepted as an ID.
- modulesKIT: a `pact.json` whose Pact of Fellowship names a tier that is no base tier is
  refused when the tb1 module starts, with the tiers named, instead of `KeyError`.
- modulesKIT: `!tb1.search` with a blank query (only spaces or tabs) gets the usage hint.
- modulesKIT: `!tb1.utils.roll` and `!tb1.utils.dq` errors read as sentences ("pulls must
  be between 1 and 100, got 0") instead of `ValueError('...')`; a roll whose base rarity
  has no unit left once Pact of Fellowship units are removed says so.
- LuraminaKIT: a failed command no longer sends its attachments next to the error message;
  attachments only go with a successful reply.
- LuraminaKIT: if a startup step fails (e.g. the owner lookup), the other steps are
  cancelled instead of running on against a closed HTTP session.
- LuraminaKIT: an empty `model name` in `/proc/cpuinfo` falls back to py-cpuinfo for
  `/status` instead of leaving the CPU name out.

## 2026-11-25 — contractsKIT 0.2.0, modulesKIT 0.1.0, LuraminaKIT 0.2.0

### Added

- Developer tooling: a root `pyproject.toml` holding the lint, format, type-check and test
  configuration for the whole monorepo, and a `dev` dependency group (ruff, basedpyright,
  pylint, pytest, radon, vulture) installed with `pip install --group dev` (pip 25.1+).
  See the "Checks" section of [`HOWTO.md`](HOWTO.md).
- A test suite under `tests/`, one folder per package (117 tests).
- Logging: the `LOG_LEVEL` environment variable sets the level of every logger (default
  `INFO`; debug messages now actually appear with `LOG_LEVEL=DEBUG`), and
  `LOG_TO_CONSOLE=0` keeps the log file only.
- contractsKIT: `load_launcher_config`, the `-c/--configuration` handling shared by every
  launcher; a missing, unreadable or invalid config file exits with code 1 and the reason
  logged. `CategoryHelp` is exported from the package.
- LuraminaKIT: slash commands reach guilds that add the bot after it started
  (`on_guild_join`).
- `run.py`: each module's console output is saved to
  `modulesKIT/logs/main_<name>.stderr.log`, so a module that crashes before its logging
  starts (e.g. an import error) leaves its traceback there.

### Changed

- `run.py` waits until each auto-start module answers its `/url-list` (up to 15 s) before
  starting the bot, instead of a fixed 3 s pause the bot's first poll could beat.
- LuraminaKIT: messages from bots are ignored, so two bots sharing a prefix no longer
  answer each other.
- LuraminaKIT: an unknown command gets a "did you mean ...?" reply only when a close match
  exists; otherwise the bot stays silent.
- LuraminaKIT: errors read for users: a wrong argument names the parameter and the
  problem (instead of "HTTP 422"), a slow module says how long it was given, an
  unreachable one says so.
- LuraminaKIT: modules are polled concurrently, at startup and on `/reload`; an unreachable
  module or an invalid manifest is skipped (logged) without keeping the others from
  loading, and a message arriving during a reload never sees a half-built command list.
- LuraminaKIT: slash commands are synced once per guild instead of on every reconnect
  (syncing is heavily rate-limited), and `/reload` acknowledges immediately, so a slow
  module can no longer make it fail with "Unknown interaction".
- LuraminaKIT: `/status` reads its metrics off the event loop, and the slow CPU-model probe
  runs once at startup instead of blocking the first `/status`.
- LuraminaKIT: a command's reply and its attachments are fetched in parallel.
- LuraminaKIT: the single-instance guard is an OS file lock on
  `LuraminaKIT/logs/luraminakit.lock` (it was a PID file named `lurainakit.lock`): released
  automatically when the process dies, so there is no stale lock and no false positive
  from a reused PID.
- LuraminaKIT: `bot_params.cmd_prefix` must be non-empty (default `"!"`); an empty prefix
  made every message a command.
- LuraminaKIT: `DiscordClient` takes keyword arguments only
  (`DiscordClient(intents=..., custom_config=...)`).
- modulesKIT: anyquotes draws every quote with equal probability, whichever file holds it
  (a file was picked first, which made a quote of a small file far likelier than one of a
  big file), and keeps only row offsets in memory.
- modulesKIT: anyquotes reads its files as plain `;`-separated text, keeping a `"` inside
  a quote as a literal character; with no `template` configured, quotes render as
  `<quote>` then `> <author>` instead of an empty string.
- modulesKIT: tb1 wiki links point to the Terra Battle Wiki's new home,
  https://terrabattle.wiki.gg (it moved from Fandom).
- modulesKIT: tb1 names match without accents (`Nakupi` finds `Nakupí`) and with a Latin
  `O` for Omicron; Omicron II/III forms are distinct entries (49 companions could
  not be reached).
- modulesKIT: llm settings are validated at startup (types and ranges, e.g. `timeout`
  > 0 and <= 115 s); an invalid value stops the module with a clear error instead of being
  silently replaced. `llm.chat` advertises its timeout + 5 s, so the module's own "no
  reply within N s" message reaches the user.
- modulesKIT: views take `module_name` and `modules_config` as required arguments and get
  `self.data_dir` / `self.module_data`; `add_route`'s options after `methods` are
  keyword-only.
- modulesKIT: command names and aliases are checked at startup: an uppercase name (users'
  input is lowercased, so it could never be called) or an alias repeating its own route's
  name stops the module; a `command_help.json` hint for an unknown parameter is logged.
- modulesKIT: a module's manifest advertises `response_model` by name
  (`StandardResponse[str]`).
- contractsKIT: `StatusFunction` is a `StrEnum`; `StandardResponse` uses Python 3.12
  generic syntax (no change for callers).

### Fixed

- modulesKIT: event cards embed their banner picture and no longer the wiki page's
  preview (the opposite of what was intended; the wiki's preview may not load since
  its move to wiki.gg).
- LuraminaKIT: a code block cut across two messages is closed and reopened (with its
  language tag), so Discord no longer shows the middle of a long block as plain text.
- LuraminaKIT: blank replies no longer produce an empty message Discord rejects, and a
  module answering success with no data no longer makes the bot post "None".
- LuraminaKIT: any whitespace (newlines, tabs) separates arguments; a lone prefix, `!!!`
  or `! cmd` is no longer treated as a command.
- LuraminaKIT: discord.py log lines are no longer printed twice.
- modulesKIT: tb1 pact rolls use the real fractional rates (4.5% / 4.5% instead of
  5% / 4%); an empty rarity pool is a clear error instead of an HTTP 500.
- modulesKIT: `!tb1.buddy Healing Wand` (a multi-word name) is looked up as a name instead
  of failing as two unknown filters.
- modulesKIT: five tb1 item names showed `&#39;` instead of an apostrophe.
- modulesKIT: an empty or header-only quote file is skipped instead of crashing anyquotes
  at startup.
- modulesKIT: the llm module closes its HTTP session on shutdown.

### Removed

- modulesKIT: the `fastapi-cli` dependency and the `# fastapi dev main_*.py` hints (there is
  no module-level app to run that way).
- modulesKIT: the one-off `data/anyquotes/check_aq.py` script and the unused "Road" blocks
  of tb1's `pact.json`.

## 2026-08-05 — contractsKIT 0.1.0, modulesKIT 0.0.1, LuraminaKIT 0.1.0

First release.

### Added

- contractsKIT: the shared contract — `StandardResponse[T]` (`{status, data, error}`),
  `ModuleManifest` / `RouteDescriptor` / `ParamDescriptor` — and rotating-file logging for
  the launchers.
- modulesKIT: one FastAPI service per module, each advertising its routes at
  `/api/<module>/url-list`, with optional per-module `command_help.json` for `/help`
  wording.
- modulesKIT: `anyquotes` module (port 8001): random quotes through a configurable
  template.
- modulesKIT: `tb1` module (port 8002), a Terra Battle 1 companion: pact-roll simulation,
  daily-quest forecast, character/monster/item/companion lookups, recode pairs, and
  dozens of event/boss info cards driven by `data/tb1/events.json`, some with a flowchart
  attachment.
- modulesKIT: `llm` module (port 8003, `auto_start: false`): chat completions through a
  locally-running OpenAI-compatible server such as llama.cpp's `llama-server`.
- modulesKIT: per-route timeouts (`add_route(..., timeout=...)`, 5 s by default, at most
  120 s), so a slow route like `llm.chat` can wait longer without slowing every command.
- LuraminaKIT: the Discord bot — discovers modules over HTTP and proxies `!`-prefixed
  messages to them; `/help` (drill-down by dotted command name), `/status` and owner-only
  `/reload` slash commands; replies split to Discord's 2000-character limit.
- LuraminaKIT: `/status` shows host CPU, RAM and GPU metrics (Nvidia through NVML, AMD
  temperature through hwmon) in an embed, leaving out what a machine can't report.
- LuraminaKIT: the last parameter of a command takes every remaining word
  (`!tb1.char Jade Dragon` sends `Jade Dragon`, not `Jade`).
- `run.py` at the repository root starts every `auto_start` module, then the bot.

### Changed

- modulesKIT: the per-module settings key in `config.json` is `data` (was `datas`).
