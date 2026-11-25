#!/usr/bin/env python3
"""Shared logging setup for modulesKIT/LuraminaKIT launcher scripts.

The level is set once here, for every logger: `INFO` by default, or the value of the
`LOG_LEVEL` environment variable (e.g. `LOG_LEVEL=DEBUG python main.py`). Modules
create their logger with `logging.getLogger(__name__)` and never set its level.
`LOG_TO_CONSOLE=0` keeps the log file only (`run.py` sets it for the modules it
starts, whose console output it saves to a file of its own).
"""

import logging
import os
from logging.handlers import RotatingFileHandler

from contractsKIT.logreset import reset_logging

_DEFAULT_MAX_BYTES = 5 * 1024 * 1024
_DEFAULT_BACKUP_COUNT = 5
_FORMAT = "[%(asctime)s] [%(process)s] [%(name)s] [%(levelname)s]: %(funcName)s -- %(message)s"
LOG_LEVEL_VARIABLE = "LOG_LEVEL"
LOG_TO_CONSOLE_VARIABLE = "LOG_TO_CONSOLE"


def configure_launcher_logging(
    logger: logging.Logger,
    log_file_stem: str,
    max_bytes: int = _DEFAULT_MAX_BYTES,
    backup_count: int = _DEFAULT_BACKUP_COUNT,
) -> None:
    """Initialize logging consistently across launcher scripts.

    The log file rotates once it reaches `max_bytes`, keeping up to `backup_count`
    older files (`<log_file_stem>.log.1`, `.2`, ...) before the oldest is discarded.

    Args:
        logger: The launcher's own logger.
        log_file_stem: The stem for the log file name.
        max_bytes: Size in bytes a log file may reach before it rolls over.
            Defaults to 5 MiB.
        backup_count: Number of rotated log files to keep. Defaults to 5.
    """
    reset_logging()

    requested = os.environ.get(LOG_LEVEL_VARIABLE, "INFO").upper()
    level = logging.getLevelNamesMapping().get(requested, logging.INFO)
    handlers: list[logging.Handler] = [
        RotatingFileHandler(
            f"{log_file_stem}.log",
            mode="a",
            maxBytes=max_bytes,
            backupCount=backup_count,
            encoding="utf-8",
        )
    ]
    if os.environ.get(LOG_TO_CONSOLE_VARIABLE) != "0":
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=level, format=_FORMAT, handlers=handlers)
    logger.setLevel(level)
    if requested not in logging.getLevelNamesMapping():
        logger.warning("Unknown %s=%r -- using INFO", LOG_LEVEL_VARIABLE, requested)
