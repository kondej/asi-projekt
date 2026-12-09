import re
from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from asi_project.api.settings import (
    DEFAULT_DATABASE_URL,
    DEFAULT_MODEL_PATH,
    ApiSettings,
)

PIN_RE = re.compile(r"^([A-Za-z0-9_.\-]+)(\[[^\]]*\])?==([^\s#]+)$")
ENV_VARS = ("API_KEY", "MODEL_PATH", "PERSISTENCE_MODE", "DATABASE_URL")


def _clear_api_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def _parse_pinned_requirements(path: Path) -> dict[str, str]:
    pins: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#"):
            match = PIN_RE.match(line)
            assert match, f"{path.name}: niepoprawnie przypięta linia: {line!r}"
            pins[match.group(1).lower()] = match.group(3)
    return pins


def test_settings_defaults_without_env(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_api_env(monkeypatch)
    settings = ApiSettings(_env_file=None)
    assert settings.api_key == ""
    assert settings.model_path == DEFAULT_MODEL_PATH
    assert settings.persistence_mode == "sql"
    assert settings.database_url == DEFAULT_DATABASE_URL


def test_settings_reads_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_api_env(monkeypatch)
    monkeypatch.setenv("API_KEY", "env-token-123")
    monkeypatch.setenv("MODEL_PATH", "/models/prod")
    monkeypatch.setenv("PERSISTENCE_MODE", "DISABLED")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///./custom.db")

    settings = ApiSettings(_env_file=None)
    assert settings.api_key == "env-token-123"
    assert settings.model_path == Path("/models/prod")
    assert settings.persistence_mode == "disabled"
    assert settings.database_url == "sqlite:///./custom.db"


def test_settings_reads_env_file_and_env_overrides(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    _clear_api_env(monkeypatch)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "API_KEY=file-token",
                "MODEL_PATH=models/from_file",
                "PERSISTENCE_MODE=sql",
                "DATABASE_URL=sqlite:///./from_file.db",
                "UNRELATED_VAR=ignored",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    from_file = ApiSettings(_env_file=env_file)
    assert from_file.api_key == "file-token"
    assert from_file.model_path == Path("models/from_file")
    assert from_file.persistence_mode == "sql"
    assert from_file.database_url == "sqlite:///./from_file.db"

    monkeypatch.setenv("API_KEY", "override-token")
    monkeypatch.setenv("PERSISTENCE_MODE", "disabled")
    overridden = ApiSettings(_env_file=env_file)
    assert overridden.api_key == "override-token"
    assert overridden.persistence_mode == "disabled"
    assert overridden.model_path == Path("models/from_file")


def test_settings_rejects_invalid_persistence_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_api_env(monkeypatch)
    with pytest.raises(ValidationError):
        ApiSettings(_env_file=None, persistence_mode="redis")


def test_settings_requires_database_url_when_sql_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_api_env(monkeypatch)
    with pytest.raises(ValidationError):
        ApiSettings(_env_file=None, persistence_mode="sql", database_url="   ")

    disabled = ApiSettings(_env_file=None, persistence_mode="disabled", database_url="")
    assert disabled.persistence_mode == "disabled"


def test_settings_rejects_empty_model_path(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_api_env(monkeypatch)
    with pytest.raises(ValidationError):
        ApiSettings(_env_file=None, model_path="   ")


def test_settings_repr_hides_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_api_env(monkeypatch)
    secret = "super-secret-value-xyz"
    settings = ApiSettings(_env_file=None, api_key=secret)
    assert secret not in repr(settings)
    assert secret not in str(settings)


def test_env_example_exists_and_loads_with_settings(
    repo_root: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_api_env(monkeypatch)
    env_example = repo_root / ".env.example"
    assert env_example.is_file()

    content = env_example.read_text(encoding="utf-8")
    for var in ENV_VARS:
        assert f"{var}=" in content

    loaded = ApiSettings(_env_file=env_example)
    assert loaded.api_key == "needs-to-be-set-api-key"
    assert loaded.persistence_mode in {"sql", "disabled"}
    assert loaded.database_url.startswith("sqlite:")


def test_api_requirements_pinned_and_compatible_with_constraints_and_ci(repo_root: Path) -> None:
    api_reqs = _parse_pinned_requirements(repo_root / "requirements" / "api.txt")
    constraints = _parse_pinned_requirements(repo_root / "constraints.txt")
    preflight_s4 = _parse_pinned_requirements(repo_root / "requirements" / "preflight-s4.txt")

    for pkg, version in preflight_s4.items():
        assert api_reqs.get(pkg) == version, f"Niespójna wersja {pkg} w requirements/api.txt"

    for pkg, version in api_reqs.items():
        if pkg in constraints:
            assert version == constraints[pkg], f"{pkg}: api.txt ({version}) != constraints.txt"

    workflow = yaml.safe_load((repo_root / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    commands = "\n".join(step.get("run", "") for step in workflow["jobs"]["checks"]["steps"])
    assert "requirements/api.txt" in commands
    assert commands.index("requirements/api.txt") < commands.index("pytest")
    assert commands.index("requirements/api.txt") < commands.index("python -m pip check")
