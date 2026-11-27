# Installing LuraminaKIT

`LuraminaKIT` depends on the sibling [`contractsKIT`](../contractsKIT) project, so both need to be installed editable into the same virtual environment. It also needs at least one [modulesKIT](../modulesKIT) module running to have any commands to proxy.

## Prerequisites

- **Python 3.12 or newer** (required — `LuraminaKIT` uses `typing.override`, a 3.12 feature).
- **git**.
- A Discord bot application, set up in [Discord's developer portal](https://discord.com/developers/applications):
  - its bot **token** (Bot > Reset Token), for `.env` (step 5);
  - both privileged intents turned on under Bot > **Privileged Gateway Intents**: **Message Content** (to read `!` commands) and **Server Members** (`main.py` requests both; without them the bot can't log in);
  - the bot invited to your server with the **`bot`** and **`applications.commands`** scopes (OAuth2 > URL Generator) — `applications.commands` is what lets `/help`, `/status` and `/reload` appear — with at least the permissions to view channels, send messages and attach files.

## 1. Get Python 3.12+

Install Python 3.12 or newer (and git) for your system — Windows, Debian/Ubuntu and Arch Linux instructions are in the root [`INSTALL.md`](../INSTALL.md#1-get-python-312). Check with `python3.12 --version` (Linux) or `py -3.12 --version` (Windows).

## 2. Clone the repository

`LuraminaKIT` expects `contractsKIT` to be checked out as a sibling folder:

```bash
git clone <this-repo-url> Discord_Bot
cd Discord_Bot
ls   # should show both contractsKIT/ and LuraminaKIT/
```

## 3. Create and activate a virtual environment

From the repository root:

**Linux (Debian/Ubuntu or Arch):**
```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

**Windows (PowerShell):**
```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
```
> If PowerShell refuses to run the activation script: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` (once, as the current user).

Your prompt should now be prefixed with `(.venv)`.

## 4. Install, editable

`contractsKIT` first, since `LuraminaKIT` depends on it:

```bash
pip install --upgrade pip
pip install -e ./contractsKIT -e ./LuraminaKIT
```

This pulls in `LuraminaKIT`'s third-party dependencies too (discord.py, aiohttp, pydantic, pydantic-settings, python-dotenv, langchain-text-splitters, psutil, nvidia-ml-py, py-cpuinfo). `nvidia-ml-py` and `py-cpuinfo` feed `/status`'s GPU and CPU readings (on Linux the CPU model is read from `/proc/cpuinfo`, `py-cpuinfo` being the fallback); `nvidia-ml-py` installs fine without an Nvidia card (its readings are then simply left out).

## 5. Configure

Configuration is split across two files, merged at startup:

- **`config.json`** (not part of the installed package, safe to edit freely):
  - `bot_params` — the bot's behavior:

    | Key | Default | Meaning |
    |---|---|---|
    | `cmd_prefix` | `"!"` | Prefix of module commands. Must not be empty (startup fails otherwise). |
    | `activities` | `[]` | Presence texts, cycled hourly; empty shows `/help for commands`. |
    | `modules_base_route` | `""` | Scheme and host the modules listen on (`"http://127.0.0.1"` in the shipped file). |
    | `modules_api_routes` | `""` | Path appended to a module's prefix to reach its manifest (`"/url-list"` in the shipped file). |
    | `bot_name` | `""` | Display name, informative. |

  - `modules` — the modulesKIT modules to poll for commands (`name`/`port`/`prefix` must match that module's own `modulesKIT/config.json` entry).
- **`.env`** — your Discord bot token, kept separate so it's never accidentally committed:
  ```bash
  cp LuraminaKIT/.env.example LuraminaKIT/.env
  ```
  then edit `LuraminaKIT/.env` and set `DISCORD_TOKEN=<your token>`. `.env` is gitignored.

## 6. Run

With at least one modulesKIT module already running:

```bash
python LuraminaKIT/main.py
```

Works from any directory — the launcher resolves its own `config.json`, `.env`, and `logs/` relative to its own location. Pass `-c /path/to/other-config.json` to use a different config file.

The bot reads the modules' commands once at startup: a module started later is picked up by `/reload` (owner-only) without restarting the bot. Only one bot process can run at a time (`logs/luraminakit.lock`); a second one exits with an error.

## Optional: voice dependencies

A future voice/music module will need voice support, which discord.py only enables with its `[voice]` extra (it pulls in PyNaCl). It's declared separately so it isn't installed by default:

```bash
pip install -e "./LuraminaKIT[voice]"
```

Audio playback also needs `ffmpeg` on the system `PATH` (not pip-installable).
