"""Logging setup, called once by every process entry point."""

import logging

_FORMAT = "%(asctime)s %(levelname)s %(name)s | %(message)s"


def configure_logging(level: int = logging.INFO) -> None:
    """Send application logs to stderr. Never log memory content or secrets."""
    logging.basicConfig(level=level, format=_FORMAT)
    logging.getLogger("httpx").setLevel(logging.WARNING)
