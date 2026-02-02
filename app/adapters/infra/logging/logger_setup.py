from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def _app_dir() -> Path:
    return Path(__file__).resolve().parents[3]


def setup_logger(app_name: str = "manifesto_neon_hex") -> logging.Logger:
    logger = logging.getLogger(app_name)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    if logger.handlers:
        return logger

    base_dir = _app_dir()
    log_dir = base_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "app.log"

    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(threadName)s | %(name)s | %(message)s"
    )

    fh = RotatingFileHandler(
        log_file, maxBytes=2_000_000, backupCount=5, encoding="utf-8"
    )
    fh.setLevel(logging.INFO)
    fh.setFormatter(fmt)

    ch = logging.StreamHandler()
    ch.setLevel(logging.INFO)
    ch.setFormatter(fmt)

    logger.addHandler(fh)
    logger.addHandler(ch)
    logger.info("Logger inicializado. log_file=%s", str(log_file))
    return logger
