"""Offline configuration tests for the optional Vertex Gemini adapter."""

import pytest

from samanvaya.intelligence.adapters.gemini import VertexGemini


_KEYS = ("GOOGLE_CLOUD_PROJECT", "MODEL_LOCATION", "TEXT_MODEL")


@pytest.mark.parametrize("missing", _KEYS)
def test_adapter_requires_complete_configuration(monkeypatch, missing):
    values = {
        "GOOGLE_CLOUD_PROJECT": "project",
        "MODEL_LOCATION": "location",
        "TEXT_MODEL": "model",
    }
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv(missing)
    assert VertexGemini.configured() is None


def test_adapter_uses_trimmed_explicit_configuration(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", " project ")
    monkeypatch.setenv("MODEL_LOCATION", " location ")
    monkeypatch.setenv("TEXT_MODEL", " model ")
    assert VertexGemini.configured() == VertexGemini("project", "location", "model")
