from unittest.mock import Mock

import httpx
import pytest
from groq import BadRequestError, RateLimitError

from blog_writer.fallback import invoke_text

from blog_writer.models import Plan
from blog_writer.structured import invoke_structured


def test_rate_limit_switches_both_text_and_structured_calls(monkeypatch, sample_plan):
    response = httpx.Response(429, request=httpx.Request("POST", "https://example.test"))
    error = RateLimitError("quota", response=response, body={})
    client = Mock()
    client.invoke.side_effect = error
    client.with_structured_output.return_value.invoke.side_effect = error
    monkeypatch.setattr("blog_writer.fallback.gemini_text", lambda messages: "section")
    monkeypatch.setattr("blog_writer.structured.gemini_text", lambda messages, schema: sample_plan)
    assert invoke_text(client, []) == "section"
    assert invoke_structured(client, Plan, []) is sample_plan


@pytest.mark.parametrize("code", ["json_validate_failed", "invalid_request_error"])
def test_provider_400_retries_only_rejected_generations(sample_plan, code):
    error = BadRequestError("400", response=httpx.Response(400, request=httpx.Request("POST", "https://example.test")),
                            body={"error": {"code": code, "failed_generation": ""}})
    client = Mock()
    invoke = client.with_structured_output.return_value.invoke
    invoke.side_effect = [error, sample_plan]
    if code == "json_validate_failed":
        assert invoke_structured(client, Plan, []) is sample_plan
        client.with_structured_output.assert_called_with(Plan, method="json_mode")
    else:
        with pytest.raises(BadRequestError):
            invoke_structured(client, Plan, [])
        assert invoke.call_count == 1
