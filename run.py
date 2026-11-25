#!/usr/bin/env python3
"""Start every `auto_start` modulesKIT module, wait until they answer, then run the bot.

Modules are discovered from `modulesKIT/config.json` -- no hardcoded module
list here, adding a module to that config is enough to have it picked up.
Each module already logs to its own rotating file (`modulesKIT/logs/main_<name>.log`);
its console output goes to `modulesKIT/logs/main_<name>.stderr.log` instead of this
terminal, which stays free for the bot's logs. That file is where a module that
crashes before its logging starts (e.g. an import error) leaves its traceback.

Usage: `python run.py` from the repository root (or anywhere -- paths below are
resolved relative to this file, not the current working directory).

@author: Luraminaki
"""

import io
import os
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.request
from typing import IO

from modulesKIT.modules.helpers.generic_config import AppConfig

# Redirected-to-file stdout (as opposed to a real console) is block-buffered by
# default -- without this, status lines below sit in the buffer and don't reach
# the terminal/log until the buffer fills or the process exits, which defeats
# the point of a script meant to be watched live. `reconfigure` is only declared
# on the concrete `TextIOWrapper`, not the more general `TextIO` type `sys.stdout`
# is statically typed as, hence the narrowing check.
if isinstance(sys.stdout, io.TextIOWrapper):
    sys.stdout.reconfigure(line_buffering=True)

REPO_ROOT = pathlib.Path(__file__).resolve().parent
MODULES_DIR = REPO_ROOT / "modulesKIT"
BOT_DIR = REPO_ROOT / "LuraminaKIT"
MODULES_CONFIG_FILE = MODULES_DIR / "config.json"

MODULES_LOG_DIR = MODULES_DIR / "logs"
MODULE_STARTUP_TIMEOUT_SECONDS = 15.0
_POLL_INTERVAL_SECONDS = 0.25


def discover_auto_start_modules() -> dict[str, int]:
    """Modules to launch, per `modulesKIT/config.json`'s `auto_start` flag.

    Returns:
        Name -> port of every module whose config entry has `auto_start` unset or `true`.
    """
    config = AppConfig.model_validate_json(MODULES_CONFIG_FILE.read_text(encoding="utf-8"))
    return {name: entry.port for name, entry in config.modules.items() if entry.auto_start}


def launch_module(name: str, stderr: IO[bytes]) -> subprocess.Popen[bytes]:
    """Start one modulesKIT module as a background subprocess.

    Args:
        name: Module name -- its launcher is expected at `main_<name>.py`.
        stderr: Where the module's console output goes.

    Returns:
        The started process handle.
    """
    script = MODULES_DIR / f"main_{name}.py"
    args = [sys.executable, str(script)]
    # The module logs to its rotating file only; its console output (`stderr`) then
    # holds only what logging can't catch, e.g. a crash before logging is set up.
    env = os.environ | {"LOG_TO_CONSOLE": "0"}

    # Isolates the module from this console's Ctrl+C -- otherwise Windows
    # broadcasts CTRL_C_EVENT to the whole process tree, killing modules the
    # instant Ctrl+C is pressed instead of letting `shutdown_modules` below
    # shut them down in an orderly way once the bot has actually exited.
    # Passed as separate branches (not a kwargs dict) since the two platforms'
    # flags have unrelated types (`int` vs `bool`) that a single dict can't
    # express cleanly for a type checker.
    if sys.platform == "win32":
        return subprocess.Popen(
            args,
            cwd=str(MODULES_DIR),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=stderr,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )

    return subprocess.Popen(
        args,
        cwd=str(MODULES_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=stderr,
        start_new_session=True,
    )


def shutdown_modules(processes: dict[str, subprocess.Popen[bytes]]) -> None:
    """Terminate every still-running module subprocess, killing stragglers.

    Args:
        processes: Module name -> its process handle.
    """
    for proc in processes.values():
        if proc.poll() is None:
            proc.terminate()

    for name, proc in processes.items():
        try:
            _ = proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            print(f"  {name} didn't stop in time -- killing it")
            proc.kill()
            _ = proc.wait()


def wait_until_ready(processes: dict[str, subprocess.Popen[bytes]], ports: dict[str, int]) -> None:
    """Wait until every module answers its `/url-list`, has exited, or the timeout passes.

    The bot polls the modules once at startup: starting it before they listen would
    leave it without their commands until a `/reload`.

    Args:
        processes: Module name -> its process handle.
        ports: Module name -> its port.
    """
    pending = set(processes)
    deadline = time.monotonic() + MODULE_STARTUP_TIMEOUT_SECONDS
    while pending and time.monotonic() < deadline:
        for name in list(pending):
            if processes[name].poll() is not None:
                print(f"  WARNING: module {name!r} exited -- see {_log_hint(name)}")
                pending.discard(name)
            elif _answers(f"http://127.0.0.1:{ports[name]}/api/{name}/url-list"):
                print(f"  {name} ready")
                pending.discard(name)
        time.sleep(_POLL_INTERVAL_SECONDS)
    for name in pending:
        print(f"  WARNING: module {name!r} not answering yet -- see {_log_hint(name)}")


def _answers(url: str) -> bool:
    """Tell whether a local URL answers.

    Args:
        url: The URL.

    Returns:
        `True` on any HTTP answer, `False` if nothing listens yet.
    """
    try:
        with urllib.request.urlopen(url, timeout=1):
            return True
    except urllib.error.HTTPError:
        return True
    except OSError:
        return False


def _log_hint(name: str) -> str:
    """Name the two log files of a module.

    Args:
        name: Module name.

    Returns:
        Where to look.
    """
    return f"modulesKIT/logs/main_{name}.log and main_{name}.stderr.log"


def main() -> int:
    """Launch every auto-start module, wait for them, then run the bot in the foreground.

    Returns:
        The bot subprocess's own exit code.
    """
    ports = discover_auto_start_modules()
    MODULES_LOG_DIR.mkdir(exist_ok=True)

    processes: dict[str, subprocess.Popen[bytes]] = {}
    stderr_files: list[IO[bytes]] = []
    try:
        for name in ports:
            print(f"Starting module: {name}")
            stderr_files.append((MODULES_LOG_DIR / f"main_{name}.stderr.log").open("ab"))
            processes[name] = launch_module(name, stderr_files[-1])

        if processes:
            wait_until_ready(processes, ports)
        else:
            print("No modules have auto_start enabled -- starting the bot alone.")

        print("Starting LuraminaKIT bot (Ctrl+C to stop everything)...\n")
        bot = [sys.executable, str(BOT_DIR / "main.py")]
        return subprocess.run(bot, cwd=str(BOT_DIR), check=False).returncode
    finally:
        if processes:
            print("\nShutting down modules...")
            shutdown_modules(processes)
        for file in stderr_files:
            file.close()


if __name__ == "__main__":
    sys.exit(main())
