"""Redacted operational events for model calls and live sessions."""

import json
import logging
from time import monotonic
from typing import Literal

_LOG = logging.getLogger("samanvaya.intelligence")
_LOG.setLevel(logging.INFO)
Operation = Literal["text", "document", "live", "scope", "tts", "lookup_catalogue", "search_offers", "review_offer", "fill_listing"]
_USAGE_FIELDS = (
    "prompt_token_count",
    "candidates_token_count",
    "total_token_count",
    "cached_content_token_count",
    "thoughts_token_count",
)


def start_timer() -> float:
    return monotonic()


def _usage(response: object | None) -> dict[str, int]:
    metadata = getattr(response, "usage_metadata", None)
    counts = {}
    for field in _USAGE_FIELDS:
        value = getattr(metadata, field, None)
        if type(value) is int and value >= 0:
            counts[field] = value
    return counts


def record_model_operation(
    operation: Operation,
    started: float,
    *,
    response: object | None = None,
    error: BaseException | None = None,
) -> None:
    """Log bounded metadata only; never accept prompts, documents, audio or identity."""
    event: dict[str, object] = {
        "event": "model_operation",
        "operation": operation,
        "outcome": "error" if error else "ok",
        "duration_ms": max(0, round((monotonic() - started) * 1000)),
    }
    usage = _usage(response)
    if usage:
        event["usage"] = usage
    if error:
        event["error_type"] = type(error).__name__
    _LOG.log(logging.WARNING if error else logging.INFO, json.dumps(event, sort_keys=True))
