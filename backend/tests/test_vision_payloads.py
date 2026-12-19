from __future__ import annotations

import json

import httpx
from jarvis.api import RunIn
from jarvis.providers.base import ChatRequest, ImageAttachment, Message
from jarvis.providers.gemini import GeminiProvider
from jarvis.providers.openai_compat import OpenAICompatibleProvider
from pydantic import ValidationError


def _image() -> ImageAttachment:
    return ImageAttachment(mime_type="image/jpeg", data="aGVsbG8td29ybGQtaW1hZ2U=")


async def test_openai_compat_sends_image_data_url() -> None:
    seen: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "I see it"}}]})

    provider = OpenAICompatibleProvider(
        name="openai",
        base_url="https://api.example.com/v1",
        api_key="test-key",
        models=("vision-model",),
        transport=httpx.MockTransport(handler),
    )
    result = await provider.chat(
        ChatRequest(
            model="vision-model",
            messages=[Message(role="user", content="what is this?", images=(_image(),))],
        )
    )
    assert result.content == "I see it"
    content = seen["body"]["messages"][0]["content"]
    assert content[0] == {"type": "text", "text": "what is this?"}
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"] == "data:image/jpeg;base64,aGVsbG8td29ybGQtaW1hZ2U="


async def test_gemini_sends_inline_data() -> None:
    seen: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(req.content)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": "seen"}]}}]},
        )

    provider = GeminiProvider(
        name="gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        api_key="test-key",
        models=("gemini-test",),
        transport=httpx.MockTransport(handler),
    )
    result = await provider.chat(
        ChatRequest(
            model="gemini-test",
            messages=[Message(role="user", content="describe", images=(_image(),))],
        )
    )
    assert result.content == "seen"
    parts = seen["body"]["contents"][0]["parts"]
    assert parts[0] == {"text": "describe"}
    assert parts[1] == {
        "inline_data": {
            "mime_type": "image/jpeg",
            "data": "aGVsbG8td29ybGQtaW1hZ2U=",
        }
    }


def _run_payload(message: dict) -> dict:
    return {"operation": "chat", "messages": [message], "stream": False}


def test_run_in_accepts_images_on_user_messages() -> None:
    body = RunIn.model_validate(
        _run_payload(
            {
                "role": "user",
                "content": [{"type": "text", "text": "look"}],
                "images": [{"mime_type": "image/png", "data": "aGVsbG8td29ybGQtaW1hZ2U="}],
            }
        )
    )
    assert len(body.messages[0].images) == 1


def test_run_in_rejects_images_on_assistant_messages() -> None:
    try:
        RunIn.model_validate(
            _run_payload(
                {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "look"}],
                    "images": [{"mime_type": "image/png", "data": "aGVsbG8td29ybGQtaW1hZ2U="}],
                }
            )
        )
    except ValidationError as exc:
        assert "images are only allowed on user messages" in str(exc)
    else:
        raise AssertionError("assistant images should be rejected")


def test_run_in_rejects_unsupported_image_mime() -> None:
    try:
        RunIn.model_validate(
            _run_payload(
                {
                    "role": "user",
                    "content": [{"type": "text", "text": "look"}],
                    "images": [{"mime_type": "image/gif", "data": "aGVsbG8td29ybGQtaW1hZ2U="}],
                }
            )
        )
    except ValidationError:
        pass
    else:
        raise AssertionError("image/gif should be rejected")
