import io
import json
from email.message import Message
from urllib import error

import pytest

from scarlight_review import provider


def test_named_profiles_are_local_configuration_only(tmp_path):
    (tmp_path / "config.yaml").write_text("""
providers:
  Work:
    url: https://provider.example/v1/
    default_model: audit-small
    key_env: REVIEW_KEY
custom_providers:
  - {name: On-device, base_url: "http://127.0.0.1:11434/v1", model: "qwen3:4b-instruct"}
""", encoding="utf-8")
    local, hosted = provider.profiles(tmp_path)
    assert local.local and local.name == "On-device"
    assert hosted.public() == {"name": "Work", "base_url": "https://provider.example/v1",
                               "model": "audit-small", "local": False}
    assert provider.get_profile(tmp_path, "Work") == hosted
    with pytest.raises(ValueError, match="Unknown debrief provider"):
        provider.get_profile(tmp_path, "unconfigured")


@pytest.mark.parametrize("endpoint", ["http://cloud.example/v1", "https://secret@cloud.example/v1",
                                      "https://cloud.example?key=secret", "file:///tmp/chat", "https://"])
def test_profile_rejects_unsafe_urls(endpoint):
    with pytest.raises(ValueError):
        provider.Profile("work", "model", endpoint)


def test_one_tool_free_review_sends_only_redacted_selected_text(monkeypatch):
    draft = {"findings": [], "counterevidence": [], "open_questions": ["When did it change?"]}
    response = {"choices": [{"message": {"content": json.dumps(draft)}}]}

    class CapturingOpener:
        def open(self, req, timeout):
            assert req.full_url == "https://provider.example/v1/chat/completions"
            assert req.get_header("Authorization") == "Bearer local-test-value"
            body = json.loads(req.data)
            assert body["model"] == "review-model"
            assert "tools" not in body and "functions" not in body
            assert "local-test-value" not in req.data.decode()
            assert "secret-on-disk" not in req.data.decode()
            assert "person@example.com" not in req.data.decode()
            assert json.loads(body["messages"][1]["content"]) == {
                "m8": "service disabled\n[redacted]\n[redacted]\n[redacted]\nclient [redacted] --status"
            }
            return io.BytesIO(json.dumps(response).encode())

    monkeypatch.setattr(provider.request, "build_opener", lambda *args: CapturingOpener())
    monkeypatch.setenv("TEST_REVIEW_KEY", "local-test-value")
    profile = provider.Profile("Work", "review-model", "https://provider.example/v1", "TEST_REVIEW_KEY")
    result = provider.generate(profile, {"m8": (
        "service disabled\nAPI_KEY=secret-on-disk\nperson@example.com\nclient_secret: |-\n"
        "  block-canary\n  second-canary\nclient --password 'argument canary' --status"
    )})
    assert result == draft


def test_provider_does_not_redirect_or_repeat_request():
    with pytest.raises(ValueError, match="redirected"):
        provider._NoRedirect().redirect_request(None, None, 307, "", {}, "https://unselected.example")


def test_provider_response_cannot_request_tool_execution(monkeypatch):
    class ToolReturningOpener:
        def open(self, req, timeout):
            return io.BytesIO(b'{"choices":[{"message":{"tool_calls":[{}]}}]}')

    monkeypatch.setattr(provider.request, "build_opener", lambda *args: ToolReturningOpener())
    with pytest.raises(ValueError, match="invalid report"):
        provider.generate(provider.Profile("local", "m", "http://localhost:11434/v1"), {"m1": "text"})


def test_provider_failure_never_includes_response_body(monkeypatch):
    class BrokenOpener:
        def open(self, req, timeout):
            raise error.HTTPError(req.full_url, 400, "sensitive excerpt", Message(), None)

    monkeypatch.setattr(provider.request, "build_opener", lambda *args: BrokenOpener())
    with pytest.raises(ValueError, match="HTTP 400") as exc:
        provider.generate(provider.Profile("local", "m", "http://localhost:11434/v1"), {"m1": "text"})
    assert "sensitive" not in str(exc.value)


@pytest.mark.parametrize(("base_url", "name", "key_env"), [
    ("https://openrouter.ai/api/v1", "openrouter", "OPENROUTER_API_KEY"),
    ("https://api.openai.com/v1/", "openai", "OPENAI_API_KEY"),
    ("http://127.0.0.1:11434/v1", "local", ""),
])
def test_auto_profile_can_be_explicitly_selected(tmp_path, base_url, name, key_env):
    (tmp_path / "config.yaml").write_text(
        f"model: {{provider: auto, default: review-model, base_url: {base_url}}}", encoding="utf-8"
    )
    selected = provider.get_profile(tmp_path, name)
    assert selected.key_env == key_env
    assert selected.base_url == base_url.rstrip("/")


@pytest.mark.parametrize("endpoint", ["https://openrouter.ai.example/api/v1",
                                      "https://openrouter.ai/api/v1/another-path",
                                      "https://api.openai.com.evil.example/v1"])
def test_official_keys_are_never_sent_to_other_endpoints(tmp_path, endpoint):
    (tmp_path / "config.yaml").write_text(
        f"model: {{provider: auto, default: review-model, base_url: {endpoint}}}", encoding="utf-8"
    )
    assert provider.profiles(tmp_path) == []
    for key in ("OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        with pytest.raises(ValueError, match="different API endpoint"):
            provider.Profile("Explicit override", "review-model", endpoint, key)


def test_named_hosted_profile_uses_standard_key_only_on_exact_endpoint(tmp_path):
    (tmp_path / "config.yaml").write_text("""
providers:
  Work:
    url: https://openrouter.ai/api/v1
    default_model: audit-small
  Custom:
    url: https://custom.example/v1
    default_model: audit-small
    key_env: CUSTOM_REVIEW_KEY
""", encoding="utf-8")
    assert provider.get_profile(tmp_path, "Work").key_env == "OPENROUTER_API_KEY"
    assert provider.get_profile(tmp_path, "Custom").key_env == "CUSTOM_REVIEW_KEY"
