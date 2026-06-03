"""Structured JSON logging with per-run identifiers."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any


class JsonOperationFormatter(logging.Formatter):
    """Emit log records as single-line JSON objects."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        run_id = getattr(record, "run_id", None)
        if run_id:
            payload["run_id"] = run_id
        operation = getattr(record, "operation", None)
        if operation:
            payload["operation"] = operation
        extra = getattr(record, "extra_data", None)
        if extra:
            payload["data"] = extra
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]


def bind_run_logger(name: str, run_id: str, operation: str) -> logging.LoggerAdapter:
    logger = logging.getLogger(name)

    class _Adapter(logging.LoggerAdapter):
        def process(self, msg: str, kwargs: dict[str, Any]) -> tuple[str, dict[str, Any]]:
            extra = kwargs.setdefault("extra", {})
            extra["run_id"] = run_id
            extra["operation"] = operation
            return msg, kwargs

    return _Adapter(logger, {"run_id": run_id, "operation": operation})


def log_event(
    logger: logging.Logger | logging.LoggerAdapter,
    level: int,
    message: str,
    *,
    extra_data: dict[str, Any] | None = None,
) -> None:
    logger.log(level, message, extra={"extra_data": extra_data or {}})
