#!/usr/bin/env python3
"""LuraminaKIT launcher: logging, configuration, single-instance lock, then the Discord client.

Created on Sun Apr 13 12:05:32 2025

@author: Luraminaki
"""

import logging
import pathlib
import sys
import time
from importlib.metadata import version
from typing import TYPE_CHECKING

import discord

import LuraminaKIT
from contractsKIT.launcher import load_launcher_config
from contractsKIT.logging_utils import configure_launcher_logging
from LuraminaKIT.modules.clients.discord_client import DiscordClient
from LuraminaKIT.modules.helpers.settings import (
    load_config_file,
    load_env_variables,
    load_valid_config,
)
from LuraminaKIT.modules.helpers.singleton_lock import SingleInstanceLock

if TYPE_CHECKING:
    from LuraminaKIT.modules.helpers.settings import (
        Settings,
    )

logger = logging.getLogger(__name__)

SCRIPT_DIR = pathlib.Path(__file__).resolve().parent
# Names derived from the package itself, never retyped by hand (the lock file was
# once hand-typed as "lurainakit.lock").
PACKAGE_NAME = LuraminaKIT.__name__
LOCK_FILE_NAME = f"{PACKAGE_NAME.lower()}.lock"
__version__ = version(PACKAGE_NAME)


def main(config: "Settings") -> None:
    """Start the Discord client and block until it disconnects.

    Args:
        config: Loaded application configuration.
    """
    # `default()` already covers everything non-privileged, including `voice_states`
    # (voice-channel join/leave -- needed for a future voice/music module). The two
    # privileged intents below must also be toggled on for this bot application in
    # the Discord Developer Portal, under Bot > Privileged Gateway Intents.
    intents = discord.Intents.default()
    intents.message_content = (
        True  # read message text/attachments: commands, future LLM & file-reading
    )
    intents.members = True  # enumerate/track guild members: future server-management commands
    client = DiscordClient(intents=intents, custom_config=config)
    # log_handler=None: logging is already configured by the launcher; discord.py would
    # add its own handler and every discord.* line would print twice.
    client.run(config.discord_token, log_handler=None)


if __name__ == "__main__":
    m_tic = time.perf_counter()

    configure_launcher_logging(logger, str(SCRIPT_DIR / "logs" / pathlib.Path(__file__).stem))

    logger.info("Version %s", __version__)

    load_env_variables(SCRIPT_DIR / ".env")

    conf = load_launcher_config(
        SCRIPT_DIR / "config.json", lambda path: load_valid_config(load_config_file(path)), logger
    )
    crash = False

    lock_dir = SCRIPT_DIR / "logs"
    lock_dir.mkdir(parents=True, exist_ok=True)

    try:
        with SingleInstanceLock(lock_dir / LOCK_FILE_NAME):
            main(config=conf)
    # Top-level crash handler: whatever failed, log it and exit with code 1.
    except Exception:  # pylint: disable=broad-exception-caught
        crash = True
        logger.exception("App crashed at %s", time.asctime(time.localtime()))

    m_tac = time.perf_counter() - m_tic
    logger.info("Elapsed time: %s", round(m_tac, 3))

    if crash:
        sys.exit(1)

    sys.exit(0)
