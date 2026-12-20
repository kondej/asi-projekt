"""Statyczne testy obrazu API (Sprint 4): Dockerfile i .dockerignore.

Nie budują obrazu (CI nie ma modelu `production`); pilnują kontraktu z docker/README.md:
bez Condy, port z $PORT, zależności z requirements/api.txt + constraints.txt,
a w kontekście budowania nie ma danych, sekretów ani lokalnych artefaktów.
"""

import re
from pathlib import Path

import pytest

DOCKERFILE = Path("docker/api.Dockerfile")
DOCKERIGNORE = Path(".dockerignore")


@pytest.fixture
def dockerfile(repo_root: Path) -> str:
    path = repo_root / DOCKERFILE
    assert path.is_file(), f"Brak {DOCKERFILE}"
    return path.read_text(encoding="utf-8")


@pytest.fixture
def dockerignore_lines(repo_root: Path) -> list[str]:
    path = repo_root / DOCKERIGNORE
    assert path.is_file(), f"Brak {DOCKERIGNORE} w katalogu głównym"
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def _instructions(dockerfile: str) -> list[str]:
    return [line for line in dockerfile.splitlines() if line and not line.startswith("#")]


def test_dockerfile_does_not_use_conda(dockerfile: str) -> None:
    code = "\n".join(_instructions(dockerfile)).lower()
    for forbidden in ("conda", "mamba", "miniforge", "environment.yml"):
        assert forbidden not in code


def test_dockerfile_uses_python_311_slim_base(dockerfile: str) -> None:
    assert re.search(r"^FROM python:3\.11[\w.-]*slim", dockerfile, flags=re.MULTILINE)


def test_dockerfile_installs_pinned_api_and_model_dependencies(
    dockerfile: str, repo_root: Path
) -> None:
    assert "requirements/api.txt -c constraints.txt" in dockerfile
    api_requirements = (repo_root / "requirements/api.txt").read_text(encoding="utf-8")
    assert "autogluon.tabular[lightgbm,catboost]==" in api_requirements
    assert "libgomp1" in dockerfile, "LightGBM wymaga OpenMP (libgomp1)"


def test_dockerfile_listens_on_port_from_env(dockerfile: str) -> None:
    cmd = [line for line in _instructions(dockerfile) if line.startswith("CMD")]
    assert len(cmd) == 1
    assert "uvicorn asi_project.api.main:app" in cmd[0]
    assert "--port ${PORT}" in cmd[0]
    assert "--host 0.0.0.0" in cmd[0]


def test_dockerfile_has_no_secrets_and_runs_as_non_root(dockerfile: str) -> None:
    code = "\n".join(_instructions(dockerfile))
    assert "API_KEY" not in code
    assert not re.search(r"COPY\s+\.env", code)
    assert re.search(r"^USER\s+(?!root)\S+", code, flags=re.MULTILINE)


def test_dockerfile_keeps_sqlite_outside_image_on_volume_path(dockerfile: str) -> None:
    assert "DATABASE_URL=sqlite:////data/" in dockerfile


def test_dockerignore_starts_from_excluding_everything(dockerignore_lines: list[str]) -> None:
    assert dockerignore_lines[0] == "*"


@pytest.mark.parametrize(
    "pattern",
    [".env", ".env.*", ".git/", "data/01_raw/", "**/*.db", "wandb/", "**/__pycache__/"],
)
def test_dockerignore_excludes_data_secrets_artifacts_and_cache(
    dockerignore_lines: list[str], pattern: str
) -> None:
    assert pattern in dockerignore_lines


def test_dockerignore_only_lets_in_what_the_image_needs(dockerignore_lines: list[str]) -> None:
    allowed = {line[1:] for line in dockerignore_lines if line.startswith("!")}
    assert allowed == {
        "pyproject.toml",
        "README.md",
        "constraints.txt",
        "requirements/api.txt",
        "src/",
        "data/06_models/model_package/",
    }
