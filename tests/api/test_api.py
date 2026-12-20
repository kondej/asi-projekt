"""Testy aplikacji FastAPI (`asi_project.api.main`) przez `TestClient`.

Testy nie korzystają z prawdziwego modelu AutoGluon, W&B ani produkcyjnej bazy:
- `load_model_package` jest podmieniany na atrapę pakietu z lekkim modelem testowym,
- ustawienia (`get_settings`) wskazują tymczasową bazę SQLite w `tmp_path`.
Aplikacja startuje przez `lifespan`, tak jak w kontenerze.
"""

import json
import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from asi_project.api import main
from asi_project.api.auth import API_KEY_HEADER_NAME
from asi_project.api.repository import PredictionRecord
from asi_project.api.settings import ApiSettings, PersistenceMode, get_settings
from asi_project.model_package import ModelPackage

API_KEY = "test-api-key-123"
MODEL_NAME = "fake_model"
GIT_SHA = "abcdef1234567890"
EXPECTED_MODEL_VERSION = f"{MODEL_NAME}:{GIT_SHA[:7]}"

FEATURES = [
    "Administrative",
    "Administrative_Duration",
    "Informational",
    "Informational_Duration",
    "ProductRelated",
    "ProductRelated_Duration",
    "BounceRates",
    "ExitRates",
    "SpecialDay",
    "Month",
    "OperatingSystems",
    "Browser",
    "Region",
    "TrafficType",
    "VisitorType",
    "Weekend",
]


def valid_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "Administrative": 2,
        "Administrative_Duration": 45.5,
        "Informational": 0,
        "Informational_Duration": 0.0,
        "ProductRelated": 18,
        "ProductRelated_Duration": 620.0,
        "BounceRates": 0.01,
        "ExitRates": 0.025,
        "SpecialDay": 0.0,
        "Month": "Nov",
        "OperatingSystems": 2,
        "Browser": 2,
        "Region": 1,
        "TrafficType": 2,
        "VisitorType": "Returning_Visitor",
        "Weekend": False,
    }
    payload.update(overrides)
    return payload


class FakeModel:
    """Lekki model w stylu sklearn: klasa pozytywna, gdy ProductRelated >= 10."""

    classes_ = np.array([0, 1])

    def __init__(self) -> None:
        self.seen: list[pd.DataFrame] = []

    def _proba_positive(self, X: pd.DataFrame) -> np.ndarray:
        return np.where(X["ProductRelated"].to_numpy() >= 10, 0.8, 0.2)

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        self.seen.append(X.copy())
        positive = self._proba_positive(X)
        return np.column_stack([1.0 - positive, positive])

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        return (self._proba_positive(X) >= 0.5).astype("int64")


def make_fake_package() -> ModelPackage:
    metadata = {
        "dataset": "online_shoppers",
        "target": "Revenue",
        "positive_class": "true",
        "features": list(FEATURES),
        "model_format": "sklearn-joblib",
        "model_name": MODEL_NAME,
        "git_sha": GIT_SHA,
    }
    return ModelPackage(model=FakeModel(), metadata=metadata, path=None)


class FakeLoader:
    """Atrapa `load_model_package`, która liczy wywołania."""

    def __init__(self) -> None:
        self.calls = 0
        self.package = make_fake_package()

    def __call__(self, path: Path | str, **_: Any) -> ModelPackage:
        self.calls += 1
        return self.package


@pytest.fixture
def fake_loader(monkeypatch: pytest.MonkeyPatch) -> FakeLoader:
    loader = FakeLoader()
    monkeypatch.setattr(main, "load_model_package", loader)
    return loader


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "db" / "predictions.db"


@pytest.fixture
def make_client(
    tmp_path: Path, db_path: Path, fake_loader: FakeLoader
) -> Iterator[Callable[[PersistenceMode], TestClient]]:
    clients: list[TestClient] = []

    def _make(mode: PersistenceMode = "sql") -> TestClient:
        settings = ApiSettings(
            _env_file=None,
            api_key=API_KEY,
            model_path=tmp_path / "model_package",
            persistence_mode=mode,
            database_url=f"sqlite:///{db_path}",
        )
        app = main.create_app()
        app.dependency_overrides[get_settings] = lambda: settings
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield _make

    for client in clients:
        client.__exit__(None, None, None)


@pytest.fixture
def client(make_client: Callable[[PersistenceMode], TestClient]) -> TestClient:
    return make_client("sql")


def auth_headers(token: str = API_KEY) -> dict[str, str]:
    return {API_KEY_HEADER_NAME: token}


# --- /healthz ----------------------------------------------------------------


@pytest.mark.parametrize("mode", ["sql", "disabled"])
def test_healthz_without_token_returns_status_version_and_persistence(
    make_client: Callable[[PersistenceMode], TestClient], mode: PersistenceMode
) -> None:
    client = make_client(mode)

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "model_version": EXPECTED_MODEL_VERSION,
        "persistence": mode,
    }


# --- /predict: poprawne żądanie ------------------------------------------------


def test_predict_with_valid_api_key_returns_label_probability_and_version(
    client: TestClient,
) -> None:
    response = client.post("/predict", json=valid_payload(), headers=auth_headers())

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"prediction", "probability", "model_version"}
    assert body["prediction"] == 1
    assert body["probability"] == pytest.approx(0.8)
    assert body["model_version"] == EXPECTED_MODEL_VERSION


def test_predict_returns_negative_class_for_low_activity_session(client: TestClient) -> None:
    response = client.post("/predict", json=valid_payload(ProductRelated=1), headers=auth_headers())

    assert response.status_code == 200
    assert response.json()["prediction"] == 0
    assert response.json()["probability"] == pytest.approx(0.2)


def test_predict_applies_input_normalization_before_model(
    client: TestClient, fake_loader: FakeLoader
) -> None:
    response = client.post("/predict", json=valid_payload(Month="June"), headers=auth_headers())

    assert response.status_code == 200
    seen = fake_loader.package.model.seen[-1]
    assert list(seen.columns) == FEATURES
    assert seen["Month"].iloc[0] == "Jun"


# --- /predict: walidacja wejścia (422) ----------------------------------------


def _payload_without(field: str) -> dict[str, Any]:
    payload = valid_payload()
    del payload[field]
    return payload


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(_payload_without("ProductRelated"), id="missing-field"),
        pytest.param(valid_payload(PageValues=12.5), id="excluded-feature-PageValues"),
        pytest.param(valid_payload(Administrative="two"), id="string-instead-of-int"),
        pytest.param(valid_payload(Administrative=-1), id="negative-count"),
        pytest.param(valid_payload(BounceRates=1.5), id="rate-above-1"),
        pytest.param(valid_payload(Month="Smarch"), id="unknown-month"),
        pytest.param(valid_payload(VisitorType="Robot"), id="unknown-visitor-type"),
        pytest.param(valid_payload(Weekend="yes"), id="string-instead-of-bool"),
        pytest.param(valid_payload(Region=0), id="category-code-below-1"),
        pytest.param({}, id="empty-body"),
    ],
)
def test_predict_rejects_invalid_payload_with_422(
    client: TestClient, fake_loader: FakeLoader, payload: dict[str, Any]
) -> None:
    response = client.post("/predict", json=payload, headers=auth_headers())

    assert response.status_code == 422
    assert fake_loader.package.model.seen == []


def test_predict_rejects_non_json_body_with_422(client: TestClient) -> None:
    response = client.post(
        "/predict",
        content="not json",
        headers={**auth_headers(), "Content-Type": "application/json"},
    )

    assert response.status_code == 422


# --- /predict: autoryzacja (401) ------------------------------------------------


def test_predict_without_api_key_returns_401(client: TestClient, fake_loader: FakeLoader) -> None:
    response = client.post("/predict", json=valid_payload())

    assert response.status_code == 401
    assert fake_loader.package.model.seen == []


@pytest.mark.parametrize("token", ["wrong-key", "", API_KEY + "x", API_KEY.upper()])
def test_predict_with_invalid_api_key_returns_401(
    client: TestClient, fake_loader: FakeLoader, token: str
) -> None:
    response = client.post("/predict", json=valid_payload(), headers=auth_headers(token))

    assert response.status_code == 401
    assert fake_loader.package.model.seen == []


def test_predict_returns_401_when_server_has_no_api_key_configured(
    make_client: Callable[[PersistenceMode], TestClient], tmp_path: Path, db_path: Path
) -> None:
    client = make_client("sql")
    client.app.dependency_overrides[get_settings] = lambda: ApiSettings(
        _env_file=None,
        api_key="",
        model_path=tmp_path / "model_package",
        persistence_mode="sql",
        database_url=f"sqlite:///{db_path}",
    )

    response = client.post("/predict", json=valid_payload(), headers=auth_headers(""))

    assert response.status_code == 401


# --- persistence: sql / disabled -------------------------------------------------


def _read_records(db_path: Path) -> list[PredictionRecord]:
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with Session(engine) as session:
            return list(session.scalars(select(PredictionRecord).order_by(PredictionRecord.id)))
    finally:
        engine.dispose()


def test_sql_mode_saves_prediction_record(client: TestClient, db_path: Path) -> None:
    payload = valid_payload()

    response = client.post("/predict", json=payload, headers=auth_headers())

    assert response.status_code == 200
    records = _read_records(db_path)
    assert len(records) == 1
    record = records[0]
    assert record.payload == payload
    assert record.prediction == response.json()["prediction"]
    assert record.probability == pytest.approx(response.json()["probability"])
    assert record.model_version == EXPECTED_MODEL_VERSION
    assert record.timestamp is not None


def test_sql_mode_saves_one_record_per_prediction(client: TestClient, db_path: Path) -> None:
    for product_related in (1, 18, 30):
        response = client.post(
            "/predict",
            json=valid_payload(ProductRelated=product_related),
            headers=auth_headers(),
        )
        assert response.status_code == 200

    records = _read_records(db_path)
    assert [record.prediction for record in records] == [0, 1, 1]


def test_sql_mode_does_not_save_rejected_requests(client: TestClient, db_path: Path) -> None:
    client.post("/predict", json=valid_payload())
    client.post("/predict", json=valid_payload(), headers=auth_headers("wrong-key"))
    client.post("/predict", json=valid_payload(BounceRates=2.0), headers=auth_headers())

    assert _read_records(db_path) == []


def test_disabled_mode_predicts_without_saving(
    make_client: Callable[[PersistenceMode], TestClient], db_path: Path
) -> None:
    client = make_client("disabled")

    response = client.post("/predict", json=valid_payload(), headers=auth_headers())

    assert response.status_code == 200
    assert response.json()["prediction"] == 1
    assert not db_path.exists()


# --- model ładowany raz -----------------------------------------------------------


def test_model_is_loaded_once_at_startup_not_per_request(
    client: TestClient, fake_loader: FakeLoader
) -> None:
    assert fake_loader.calls == 1

    client.get("/healthz")
    for _ in range(3):
        client.post("/predict", json=valid_payload(), headers=auth_headers())

    assert fake_loader.calls == 1
    assert len(fake_loader.package.model.seen) == 3


# --- logi JSON --------------------------------------------------------------------


def _prediction_logs(caplog: pytest.LogCaptureFixture) -> list[dict[str, Any]]:
    return [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == main.PREDICTION_LOGGER_NAME
    ]


def test_each_prediction_emits_valid_json_log(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger=main.PREDICTION_LOGGER_NAME):
        response = client.post("/predict", json=valid_payload(), headers=auth_headers())
        client.post("/predict", json=valid_payload(ProductRelated=1), headers=auth_headers())

    assert response.status_code == 200
    logs = _prediction_logs(caplog)
    assert len(logs) == 2
    first = logs[0]
    assert first["event"] == "prediction"
    assert first["severity"] == "INFO"
    assert first["endpoint"] == "/predict"
    assert first["model_version"] == EXPECTED_MODEL_VERSION
    assert first["prediction"] == response.json()["prediction"]
    assert first["probability"] == pytest.approx(response.json()["probability"])
    assert first["persistence"] == "sql"
    assert isinstance(first["latency_ms"], int | float)
    assert first["latency_ms"] >= 0
    assert first["timestamp"]
    assert logs[1]["prediction"] == 0


def test_prediction_log_reports_disabled_persistence(
    make_client: Callable[[PersistenceMode], TestClient], caplog: pytest.LogCaptureFixture
) -> None:
    client = make_client("disabled")

    with caplog.at_level(logging.INFO, logger=main.PREDICTION_LOGGER_NAME):
        client.post("/predict", json=valid_payload(), headers=auth_headers())

    assert [log["persistence"] for log in _prediction_logs(caplog)] == ["disabled"]


def test_rejected_requests_do_not_emit_prediction_log(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger=main.PREDICTION_LOGGER_NAME):
        client.post("/predict", json=valid_payload())
        client.post("/predict", json=valid_payload(Month="Smarch"), headers=auth_headers())

    assert _prediction_logs(caplog) == []


def test_logs_do_not_contain_api_key(
    client: TestClient,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with caplog.at_level(logging.DEBUG):
        client.get("/healthz")
        client.post("/predict", json=valid_payload(), headers=auth_headers())
        client.post("/predict", json=valid_payload(), headers=auth_headers("wrong-key"))

    captured = capsys.readouterr()
    assert _prediction_logs(caplog)
    assert API_KEY not in caplog.text
    assert API_KEY not in captured.out
    assert API_KEY not in captured.err
    for log in _prediction_logs(caplog):
        assert not any("key" in field.lower() for field in log)
