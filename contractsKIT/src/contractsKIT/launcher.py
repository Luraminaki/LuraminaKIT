#!/usr/bin/env python3
"""Configuration loading shared by the modulesKIT and LuraminaKIT launcher scripts.

@author: Luraminaki
"""

import argparse
import pathlib
import sys
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import logging
    from collections.abc import Callable


def load_launcher_config[ConfigT](
    default_config_file: pathlib.Path,
    load: "Callable[[pathlib.Path], ConfigT]",
    logger: "logging.Logger",
) -> ConfigT:
    """Load the configuration file named by `-c/--configuration`, or the default one.

    Args:
        default_config_file: File used when `-c` isn't given; resolve it from the
            launcher's own `__file__`, never from the working directory.
        load: Reads and validates the file.
        logger: Where the outcome is logged.

    Returns:
        The loaded configuration.

    Raises:
        SystemExit: With code 1 if the file is missing, unreadable or invalid (logged).
    """
    parser = argparse.ArgumentParser()
    _ = parser.add_argument("-c", "--configuration", help="Configuration file location")
    given: str | None = parser.parse_args().configuration
    config_file = pathlib.Path(given) if given is not None else default_config_file

    if not config_file.is_file():
        logger.error("%s does not exist -- Aborting", config_file)
        sys.exit(1)
    try:
        config = load(config_file)
    except (OSError, ValueError) as err:  # unreadable, bad JSON, or failed validation
        logger.error("Loading %s failed -- %s", config_file, err)
        sys.exit(1)

    logger.info("Current time is: %s", time.asctime(time.localtime()))
    logger.info("%s acquired", config_file)
    return config
