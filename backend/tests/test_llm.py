from __future__ import annotations

from app.services.llm import LLMConfig, _is_retryable_status


def test_normalized_base_appends_v1():
    assert LLMConfig(base_url="http://127.0.0.1:8000").normalized_base == "http://127.0.0.1:8000/v1"


def test_normalized_base_keeps_existing_v1():
    assert LLMConfig(base_url="http://127.0.0.1:8000/v1").normalized_base == "http://127.0.0.1:8000/v1"


def test_normalized_base_handles_openai_suffix():
    assert LLMConfig(base_url="http://host/openai").normalized_base == "http://host/openai/v1"


def test_normalized_base_strips_trailing_slash():
    assert LLMConfig(base_url="http://host/v1/").normalized_base == "http://host/v1"


def test_ready_requires_base_and_model():
    assert not LLMConfig(base_url="http://host", model="").ready
    assert not LLMConfig(base_url="", model="qwen").ready
    assert LLMConfig(base_url="http://host", model="qwen").ready


def test_retryable_gateway_statuses():
    assert _is_retryable_status(429)
    assert _is_retryable_status(502)
    assert _is_retryable_status(503)
    assert _is_retryable_status(504)
    assert not _is_retryable_status(400)
    assert not _is_retryable_status(401)
