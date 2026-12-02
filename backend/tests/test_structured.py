from unittest.mock import Mock

import httpx
import pytest
from groq import BadRequestError

from blog_writer.models import Plan
from blog_writer.structured import invoke_structured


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
