from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from asi_project.api.repository import (
    DisabledPredictionRepository,
    PredictionRecord,
    SqlPredictionRepository,
    create_repository,
    create_repository_from_settings,
)
from asi_project.api.settings import ApiSettings

PAYLOAD = {
    "Administrative": 2,
    "Administrative_Duration": 45.5,
    "Month": "Nov",
    "VisitorType": "Returning_Visitor",
    "Weekend": False,
}


def _sqlite_url(path: Path) -> str:
    return f"sqlite:///{path}"


def _read_records(db_path: Path) -> list[PredictionRecord]:
    engine = create_engine(_sqlite_url(db_path))
    try:
        with Session(engine) as session:
            return list(session.scalars(select(PredictionRecord)))
    finally:
        engine.dispose()


def test_sql_mode_saves_record_to_database_file(tmp_path: Path) -> None:
    db_path = tmp_path / "predictions.db"
    repository = SqlPredictionRepository(_sqlite_url(db_path))

    repository.save(payload=PAYLOAD, prediction=1, probability=0.73, model_version="v1")

    records = _read_records(db_path)
    assert len(records) == 1
    record = records[0]
    assert record.payload == PAYLOAD
    assert record.prediction == 1
    assert record.probability == pytest.approx(0.73)
    assert record.model_version == "v1"
    assert record.timestamp is not None
    repository.dispose()


def test_sql_mode_saves_every_call_as_separate_row(tmp_path: Path) -> None:
    repository = SqlPredictionRepository(_sqlite_url(tmp_path / "predictions.db"))

    repository.save(payload=PAYLOAD, prediction=0, probability=0.1, model_version="v1")
    repository.save(payload=PAYLOAD, prediction=1, probability=0.9, model_version="v1")

    assert repository.count() == 2
    repository.dispose()


def test_sql_mode_creates_table_without_manual_ddl(tmp_path: Path) -> None:
    db_path = tmp_path / "predictions.db"
    repository = SqlPredictionRepository(_sqlite_url(db_path))

    engine = create_engine(_sqlite_url(db_path))
    try:
        assert "predictions" in inspect(engine).get_table_names()
        columns = {column["name"] for column in inspect(engine).get_columns("predictions")}
    finally:
        engine.dispose()
    assert {"timestamp", "payload", "prediction", "probability", "model_version"} <= columns
    repository.dispose()


def test_sql_mode_creates_missing_database_directory(tmp_path: Path) -> None:
    db_path = tmp_path / "nested" / "dir" / "predictions.db"
    repository = SqlPredictionRepository(_sqlite_url(db_path))

    repository.save(payload=PAYLOAD, prediction=1, probability=0.5, model_version="v1")

    assert db_path.exists()
    repository.dispose()


def test_sql_mode_keeps_data_after_reopening_database(tmp_path: Path) -> None:
    url = _sqlite_url(tmp_path / "predictions.db")
    first = SqlPredictionRepository(url)
    first.save(payload=PAYLOAD, prediction=1, probability=0.6, model_version="v1")
    first.dispose()

    second = SqlPredictionRepository(url)

    assert second.count() == 1
    second.dispose()


def test_sql_mode_works_with_in_memory_database() -> None:
    repository = SqlPredictionRepository("sqlite://")

    repository.save(payload=PAYLOAD, prediction=0, probability=0.2, model_version="v1")

    assert repository.count() == 1
    repository.dispose()


def test_disabled_mode_has_same_interface_and_does_not_write(tmp_path: Path) -> None:
    db_path = tmp_path / "predictions.db"
    repository = DisabledPredictionRepository()

    repository.save(payload=PAYLOAD, prediction=1, probability=0.73, model_version="v1")

    assert repository.mode == "disabled"
    assert repository.count() == 0
    assert not db_path.exists()


def test_create_repository_selects_implementation_by_mode(tmp_path: Path) -> None:
    sql_repository = create_repository("sql", _sqlite_url(tmp_path / "predictions.db"))
    disabled_repository = create_repository("disabled", _sqlite_url(tmp_path / "unused.db"))

    assert isinstance(sql_repository, SqlPredictionRepository)
    assert isinstance(disabled_repository, DisabledPredictionRepository)
    assert not (tmp_path / "unused.db").exists()
    sql_repository.dispose()


def test_create_repository_rejects_unknown_mode(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="persistence"):
        create_repository("postgres", _sqlite_url(tmp_path / "predictions.db"))  # type: ignore[arg-type]


def test_create_repository_from_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PERSISTENCE_MODE", "sql")
    monkeypatch.setenv("DATABASE_URL", _sqlite_url(tmp_path / "predictions.db"))
    sql_repository = create_repository_from_settings(ApiSettings(_env_file=None))

    monkeypatch.setenv("PERSISTENCE_MODE", "disabled")
    disabled_repository = create_repository_from_settings(ApiSettings(_env_file=None))

    assert sql_repository.mode == "sql"
    assert disabled_repository.mode == "disabled"
    sql_repository.dispose()
