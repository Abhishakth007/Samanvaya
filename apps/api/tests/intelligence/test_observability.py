"""Operational model logs contain metrics, never private model content."""

import json
import logging
from types import SimpleNamespace

from samanvaya.intelligence import observability


def _event(caplog):
    records = [record for record in caplog.records if record.name == "samanvaya.intelligence"]
    assert len(records) == 1
    return json.loads(records[0].message)


def test_success_records_duration_and_available_usage(monkeypatch, caplog):
    times = iter((10.0, 10.125))
    monkeypatch.setattr(observability, "monotonic", lambda: next(times))
    caplog.set_level(logging.INFO, logger="samanvaya.intelligence")
    started = observability.start_timer()
    response = SimpleNamespace(usage_metadata=SimpleNamespace(
        prompt_token_count=12,
        candidates_token_count=5,
        total_token_count=17,
        cached_content_token_count=None,
        thoughts_token_count=0,
        private_text="must not be logged",
    ))

    observability.record_model_operation("text", started, response=response)

    assert _event(caplog) == {
        "duration_ms": 125,
        "event": "model_operation",
        "operation": "text",
        "outcome": "ok",
        "usage": {
            "candidates_token_count": 5,
            "prompt_token_count": 12,
            "thoughts_token_count": 0,
            "total_token_count": 17,
        },
    }
    assert "private" not in caplog.text


def test_failure_records_only_exception_type(monkeypatch, caplog):
    times = iter((20.0, 20.01))
    monkeypatch.setattr(observability, "monotonic", lambda: next(times))
    caplog.set_level(logging.WARNING, logger="samanvaya.intelligence")
    started = observability.start_timer()

    observability.record_model_operation(
        "document", started, error=RuntimeError("private document contents")
    )

    assert _event(caplog) == {
        "duration_ms": 10,
        "error_type": "RuntimeError",
        "event": "model_operation",
        "operation": "document",
        "outcome": "error",
    }
    assert "private document contents" not in caplog.text
