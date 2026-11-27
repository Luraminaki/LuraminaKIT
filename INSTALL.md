# Installing the whole monorepo

This is the full walkthrough for setting up all three projects together. If you only care about one project in isolation, its own `INSTALL.md` ([`contractsKIT/INSTALL.md`](contractsKIT/INSTALL.md), [`modulesKIT/INSTALL.md`](modulesKIT/INSTALL.md), [`LuraminaKIT/INSTALL.md`](LuraminaKIT/INSTALL.md)) covers the same steps without the other two — this file just avoids repeating the shared setup three times.

## Prerequisites

- **Python 3.12 or newer** (all three projects require it — `LuraminaKIT` uses `typing.override`, a 3.12 feature).
- **git**.
- A Discord bot application for `LuraminaKIT`, set up in [Discord's developer portal](https://discord.com/developers/applications):
  - its bot **token** (Bot > Reset Token), for `LuraminaKIT/.env` (step 5);
  - both privileged intents turned on under Bot > **Privileged Gateway Intents**: **Message Content** (to read `!` commands) and **Server Members** (`LuraminaKIT/main.py` requests both; without them the bot can't log in);
  - the bot invited to your server with the **`bot`** and **`applications.commands`** scopes (OAuth2 > URL Generator) — `applications.commands` is what lets `/help`, `/status` and `/reload` appear — with at least the permissions to view channels, send messages and attach files.

## 1. Get Python 3.12+

### Windows

1. Install from [python.org/downloads](https://www.python.org/downloads/) (check **"Add python.exe to PATH"**), or:
   ```powershell
   winget install Python.Python.3.12
   ```
2. Verify:
   ```powershell
   py -3.12 --version
   ```

### Debian / Ubuntu (apt)

```bash
sudo apt update
sudo apt install python3.12 python3.12-venv python3-pip git
```

If `python3.12` isn't available on your release yet, add the [deadsnakes PPA](https://launchpad.net/~deadsnakes/+archive/ubuntu/ppa) first:

```bash
sudo add-apt-repository ppa:deadsnakes/ppa
sudo apt update
sudo apt install python3.12 python3.12-venv
```

### Arch Linux (pacman)

```bash
sudo pacman -S python git
python --version   # confirm it's 3.12+
```

## 2. Clone the repository

```bash
git clone <this-repo-url> Discord_Bot
cd Discord_Bot
```

## 3. Create and activate the shared virtual environment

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

## 4. Install all three projects, editable

`contractsKIT` first, since the other two depend on it:

```bash
pip install --upgrade pip
pip install -e ./contractsKIT -e ./modulesKIT -e ./LuraminaKIT
```

Contributors also want the development tools (ruff, basedpyright, pylint, pytest, ...), declared in the root `pyproject.toml`'s `dev` dependency group (needs pip 25.1 or newer, which the `--upgrade pip` above provides):

```bash
pip install --group dev
```

See [`HOWTO.md`](HOWTO.md)'s "Checks" section for how to run them.

## 5. Configure

- **`modulesKIT/config.json`** — module ports, descriptions, per-module settings. Not part of the installed package, safe to edit freely.
- **`LuraminaKIT/config.json`** — bot behavior (`bot_params`: command prefix, presence texts, where modules listen — every key is in [`LuraminaKIT/INSTALL.md`](LuraminaKIT/INSTALL.md#5-configure)) and the list of modules to poll (`name`/`port`/`prefix` must match the corresponding `modulesKIT/config.json` entry).
- **`LuraminaKIT/.env`** — the Discord bot token, kept out of `config.json` on purpose so it's never accidentally committed. Copy the template and fill it in:
  ```bash
  cp LuraminaKIT/.env.example LuraminaKIT/.env
  ```
  then edit `LuraminaKIT/.env` and set `DISCORD_TOKEN=<your token>`. `.env` is gitignored; `.env.example` is the committed template.

## 6. Run

**All at once** — `run.py` at the repo root starts every module with `auto_start`
enabled in `modulesKIT/config.json` (defaults to `true`; set a module's own entry
to `false` to skip it, e.g. on weaker hardware — `llm` is off by default), waits
until each of them answers its `/url-list` (up to 15 s), then runs the bot in the
foreground so its logs stream to this terminal. Ctrl+C stops everything, modules
included:

```bash
python run.py
```

Modules started this way log to their file only; their console output goes to
`modulesKIT/logs/main_<name>.stderr.log`, which is where a module that crashes
before its logging is set up (e.g. an import error) leaves its traceback. If
`run.py` warns that a module exited or isn't answering, look at both files.

**Individually** — each launcher resolves its own `config.json`/`.env`/`data/`/
`logs/` relative to its own location, so these work from anywhere and don't need
`run.py` at all:

```bash
python modulesKIT/main_anyquotes.py   # starts the anyquotes FastAPI service (port 8001 by default)
python LuraminaKIT/main.py            # starts the Discord bot
```

Logs are written next to each project (`modulesKIT/logs/`, `LuraminaKIT/logs/`) and roll over automatically once they reach 5 MiB, keeping the last 5 files. Two environment variables tune them:

| Variable | Default | Effect |
|---|---|---|
| `LOG_LEVEL` | `INFO` | Log level of every logger (e.g. `LOG_LEVEL=DEBUG python run.py`). At `INFO` the bot logs the commands and mentions it receives; `DEBUG` adds the rest of the chat it sees. An unknown value falls back to `INFO` with a warning. |
| `LOG_TO_CONSOLE` | (unset) | `0` keeps the log file only, nothing on the console. `run.py` sets it for the modules it starts. |

Only one bot process can run at a time: `LuraminaKIT/logs/luraminakit.lock` holds an OS lock for as long as the bot runs (released automatically when the process ends, even after a crash), and a second instance exits with an error naming the PID of the first.

## 7. Verify

With `anyquotes` running:

```bash
curl http://127.0.0.1:8001/api/anyquotes/url-list
curl http://127.0.0.1:8001/api/anyquotes/quote
```

Both should return a JSON body shaped like `{"status": "SUCCESS", "data": ..., "error": ""}`.
