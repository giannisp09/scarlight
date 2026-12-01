"""Test that opencode-go appears in /model list when credentials are set."""

import pytest

from scarlight_cli.model_switch import list_authenticated_providers


# Minimum set of models that must be present for opencode-go no matter
# whether the picker sourced its list from curated-only or curated+models.dev.
# The curated list in scarlight_cli/models.py defines the floor; models.dev only
# ever adds names on top of it via _merge_with_models_dev.
_OPENCODE_GO_REQUIRED = {
    "kimi-k2.6",
    "kimi-k2.5",
    "glm-5.1",
    "glm-5",
    "mimo-v2-pro",
    "mimo-v2-omni",
    "minimax-m2.7",
    "minimax-m2.5",
}


@pytest.fixture(autouse=True)
def isolate_catalogs(monkeypatch):
    monkeypatch.setattr("agent.models_dev.fetch_models_dev", lambda: {})
    monkeypatch.setattr("scarlight_cli.models.get_curated_nous_model_ids", lambda: [])


@pytest.mark.parametrize("with_registry", [False, True], ids=["offline", "registry"])
def test_opencode_go_appears_when_api_key_set(monkeypatch, with_registry):
    """opencode-go should appear in list_authenticated_providers when OPENCODE_GO_API_KEY is set."""
    monkeypatch.setenv("OPENCODE_GO_API_KEY", "test-key")
    if with_registry:
        catalog = {"opencode-go": {"models": {"fixture-model": {"tool_call": True}}}}
        monkeypatch.setattr("agent.models_dev.fetch_models_dev", lambda: catalog)
    providers = list_authenticated_providers(current_provider="openrouter", max_models=50)

    # Find opencode-go in results
    opencode_go = next((p for p in providers if p["slug"] == "opencode-go"), None)

    assert opencode_go is not None, "opencode-go should appear when OPENCODE_GO_API_KEY is set"
    # This snapshot fits on one page, including any curated-only entries.
    present = set(opencode_go["models"])
    missing = _OPENCODE_GO_REQUIRED - present
    assert not missing, (
        f"opencode-go picker should include the curated floor; missing: {sorted(missing)}. "
        f"Got: {opencode_go['models']}"
    )
    assert ("fixture-model" in present) == with_registry
    assert opencode_go["source"] == ("built-in" if with_registry else "scarlight")


def test_opencode_go_not_appears_when_no_creds(monkeypatch):
    """opencode-go should NOT appear when no credentials are set."""
    monkeypatch.delenv("OPENCODE_GO_API_KEY", raising=False)
    providers = list_authenticated_providers(current_provider="openrouter")
    assert all(p["slug"] != "opencode-go" for p in providers)
