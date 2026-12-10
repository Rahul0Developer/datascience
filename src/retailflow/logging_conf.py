"""Structured logging setup.

Emits one JSON object per line so logs are greppable locally and ingestible by
cloud sinks (ADF/Databricks capture stdout/stderr) without rework.
"""

from __future__ import annotations

import json
import logging
import sys
import time
from typing import Any


class JsonLineFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created))
            + f".{int(record.msecs):03d}Z",
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        extra = getattr(record, "extra_fields", None)
        if extra:
            payload.update(extra)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


_RESERVED = set(
    logging.LogRecord("", 0, "", 0, "", None, None).__dict__.keys()
) | {"message", "asctime", "taskName"}


class StructuredAdapter(logging.LoggerAdapter):
    """LoggerAdapter allowing structured kwargs: log.info('msg', stage='ingest', rows=5).

    Must override the level helpers too — LoggerAdapter's default info()/error()
    bypass process() and forward raw kwargs to the underlying logger.
    """

    def process(self, msg, kwargs):
        extra = kwargs.pop("extra", {}) or {}
        fields = {k: v for k, v in list(kwargs.items()) if k not in _RESERVED}
        for k in fields:
            kwargs.pop(k)
        merged = dict(extra)
        if fields:
            merged["extra_fields"] = fields
        if merged:
            kwargs["extra"] = merged
        return msg, kwargs

    def debug(self, msg, *args, **kwargs): self.log(logging.DEBUG, msg, *args, **kwargs)
    def info(self, msg, *args, **kwargs): self.log(logging.INFO, msg, *args, **kwargs)
    def warning(self, msg, *args, **kwargs): self.log(logging.WARNING, msg, *args, **kwargs)
    def error(self, msg, *args, **kwargs): self.log(logging.ERROR, msg, *args, **kwargs)
    def critical(self, msg, *args, **kwargs): self.log(logging.CRITICAL, msg, *args, **kwargs)
    def exception(self, msg, *args, **kwargs):
        kwargs["exc_info"] = True
        self.log(logging.ERROR, msg, *args, **kwargs)

    def log(self, level, msg, *args, **kwargs):
        msg, kwargs = self.process(msg, kwargs)
        self.logger.log(level, msg, *args, **kwargs)


def get_logger(name: str, level: str = "INFO") -> StructuredAdapter:
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(JsonLineFormatter())
        logger.addHandler(handler)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    return StructuredAdapter(logger, None)
