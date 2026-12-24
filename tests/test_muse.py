import json
import runpy
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pytest

chat = runpy.run_path(str(Path(__file__).parents[1] / "scripts/muse/server.py"))["chat"]
question = {"role": "user", "content": "こんにちは！"}


def test_demo():
    assert "こんにちは" in chat([question], None)["reply"]


@pytest.mark.parametrize(
    "messages",
    [
        [],
        [question] * 11,
        [{"role": "system", "content": "動け"}],
        [question, question, question],
        [dict(question, content=" ")],
    ],
)
def test_invalid(messages):
    with pytest.raises(ValueError):
        chat(messages, None)


def mock_response(result):
    data = {
        "choices": [
            {"finish_reason": "stop", "message": {"content": json.dumps(result)}}
        ]
    }
    return patch(
        "urllib.request.OpenerDirector.open",
        return_value=BytesIO(json.dumps(data).encode()),
    )


def test_gateway():
    history = [question, {"role": "assistant", "content": "こんにちは"}, question]
    result = {"reply": "お元気ですか？", "gesture": "bow"}
    with mock_response(result) as call:
        assert chat(history, "dummy") == result
        request = call.call_args.args[0]
        assert request.full_url == "https://api.meta.ai/v1/chat/completions"
        payload = json.loads(request.data)
        assert payload["model"] == "muse-spark-1.3"
        assert payload["messages"][1:] == history
        assert payload["response_format"]["type"] == "json_schema"
        assert request.get_header("Authorization") == "Bearer dummy"


@pytest.mark.parametrize(
    "result",
    [
        {"reply": "動きます", "gesture": "arm"},
        {"reply": "はい", "gesture": "bow", "angle": 90},
        {"reply": "", "gesture": "march"},
        None,
    ],
)
def test_untrusted_output(result):
    with mock_response(result), pytest.raises(ValueError):
        chat([question], "dummy")
