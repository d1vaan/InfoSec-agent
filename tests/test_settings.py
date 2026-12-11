"""Контракты U-02: конфигурация из окружения и .env."""

from pathlib import Path

import pytest

from agent.settings import SettingsError, load_settings


def test_missing_extractor_model_lists_key() -> None:
    env = {"EXPLAINER_MODEL": "qwen3"}

    with pytest.raises(SettingsError) as info:
        load_settings(env=env, env_file=None)

    assert info.value.missing == ["EXTRACTOR_MODEL"]


def test_missing_both_required_lists_both() -> None:
    with pytest.raises(SettingsError) as info:
        load_settings(env={}, env_file=None)

    assert sorted(info.value.missing) == ["EXPLAINER_MODEL", "EXTRACTOR_MODEL"]


def test_environment_overrides_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "EXTRACTOR_MODEL=from-file\nEXPLAINER_MODEL=explain-file\n",
        encoding="utf-8",
    )
    env = {"EXTRACTOR_MODEL": "from-env", "EXPLAINER_MODEL": "explain-env"}

    settings = load_settings(env=env, env_file=env_file)

    assert settings.extractor_model == "from-env"
    assert settings.explainer_model == "explain-env"


def test_env_file_fills_when_environment_silent(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# комментарий\nEXTRACTOR_MODEL=file-model\nEXPLAINER_MODEL=file-explain\n\n",
        encoding="utf-8",
    )

    settings = load_settings(env={}, env_file=env_file)

    assert settings.extractor_model == "file-model"


def test_recorded_requires_existing_fixtures_dir(tmp_path: Path) -> None:
    env = {
        "LLM_BACKEND": "recorded",
        "EXTRACTOR_MODEL": "m",
        "EXPLAINER_MODEL": "m",
        "FIXTURES_DIR": str(tmp_path / "missing"),
    }

    with pytest.raises(SettingsError) as info:
        load_settings(env=env, env_file=None)

    assert "фикстур" in str(info.value)


def test_recorded_with_existing_fixtures_dir_ok(tmp_path: Path) -> None:
    (tmp_path / "fx").mkdir()
    env = {
        "LLM_BACKEND": "recorded",
        "EXTRACTOR_MODEL": "m",
        "EXPLAINER_MODEL": "m",
        "FIXTURES_DIR": str(tmp_path / "fx"),
    }

    settings = load_settings(env=env, env_file=None)

    assert settings.llm_backend == "recorded"


def test_defaults_applied() -> None:
    env = {"EXTRACTOR_MODEL": "a", "EXPLAINER_MODEL": "b"}

    settings = load_settings(env=env, env_file=None)

    assert settings.llm_backend == "local"
    assert settings.temperature == 0.0
    assert settings.timeout_s == 120.0
    assert settings.max_output_tokens == 8192
    assert settings.reasoning_effort is None
    assert settings.graph_dir == Path("data/graph")
    assert settings.prompt_version == "v1"


def test_reasoning_effort_and_token_budget_come_from_env() -> None:
    """Бюджет ответа и режим рассуждения фиксируются прогоном, а не кодом (ADR-0017)."""
    env = {
        "EXTRACTOR_MODEL": "a",
        "EXPLAINER_MODEL": "b",
        "MAX_OUTPUT_TOKENS": "4000",
        "REASONING_EFFORT": "low",
    }

    settings = load_settings(env=env, env_file=None)

    assert settings.max_output_tokens == 4000
    assert settings.reasoning_effort == "low"


def test_zero_token_budget_is_rejected() -> None:
    env = {"EXTRACTOR_MODEL": "a", "EXPLAINER_MODEL": "b", "MAX_OUTPUT_TOKENS": "0"}

    with pytest.raises(SettingsError):
        load_settings(env=env, env_file=None)


def test_api_key_is_secret() -> None:
    env = {"EXTRACTOR_MODEL": "a", "EXPLAINER_MODEL": "b", "API_KEY": "sk-123"}

    settings = load_settings(env=env, env_file=None)

    assert settings.api_key is not None
    assert "sk-123" not in repr(settings.api_key)
    assert settings.api_key.get_secret_value() == "sk-123"


def test_invalid_backend_rejected() -> None:
    env = {"EXTRACTOR_MODEL": "a", "EXPLAINER_MODEL": "b", "LLM_BACKEND": "cloudy"}

    with pytest.raises(SettingsError):
        load_settings(env=env, env_file=None)
