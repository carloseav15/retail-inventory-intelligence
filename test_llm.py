import json

import httpx
import pytest
from groq import Groq

from app.config import Settings
from app.llm import GroqModel, ModelUnavailable, QuotaUsedUp


def groq_model(handler) -> GroqModel:
    """A GroqModel whose real SDK client talks to a fake server."""
    model = GroqModel(Settings(_env_file=None, groq_api_key="test"))
    transport = httpx.Client(transport=httpx.MockTransport(handler))
    model._client = Groq(api_key="test", http_client=transport, max_retries=0)
    return model


def test_groq_tool_request_is_returned_as_a_dict():
    call = {
        "id": "abc",
        "type": "function",
        "function": {"name": "search_orders", "arguments": "{}"},
    }
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        message = {"role": "assistant", "content": None, "tool_calls": [call]}
        choice = {"index": 0, "finish_reason": "tool_calls", "message": message}
        body = {"id": "1", "object": "chat.completion", "created": 0, "model": "m"}
        return httpx.Response(200, json={**body, "choices": [choice]})

    reply = groq_model(handler).chat([{"role": "user", "content": "hi"}], [])
    assert reply["tool_calls"] == [call]
    assert sent["tool_choice"] == "auto"


def test_groq_errors_become_model_unavailable():
    model = groq_model(
        lambda request: httpx.Response(401, json={"error": {"message": "no"}})
    )
    with pytest.raises(ModelUnavailable):
        model.chat([{"role": "user", "content": "hi"}], [])


def test_fallback_model_answers_when_the_first_has_no_quota():
    asked = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(json.loads(request.content)["model"])
        if len(asked) == 1:
            return httpx.Response(429, json={"error": {"message": "no quota"}})
        message = {"role": "assistant", "content": "Hello"}
        choice = {"index": 0, "finish_reason": "stop", "message": message}
        body = {"id": "1", "object": "chat.completion", "created": 0, "model": "m"}
        return httpx.Response(200, json={**body, "choices": [choice]})

    reply = groq_model(handler).chat([{"role": "user", "content": "hi"}], [])
    assert reply["content"] == "Hello"
    assert asked == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]


def test_no_quota_on_any_model_is_reported_as_such():
    model = groq_model(
        lambda request: httpx.Response(429, json={"error": {"message": "no"}})
    )
    with pytest.raises(QuotaUsedUp):
        model.chat([{"role": "user", "content": "hi"}], [])


def test_each_provider_reports_what_it_needs():
    blank = {"groq_api_key": "", "watsonx_api_key": "", "watsonx_project_id": ""}
    groq = Settings(_env_file=None, llm_provider="groq", **blank)
    watsonx = Settings(_env_file=None, llm_provider="watsonx", **blank)
    assert groq.missing_credentials == ["GROQ_API_KEY"]
    assert watsonx.missing_credentials == ["WATSONX_API_KEY", "WATSONX_PROJECT_ID"]
