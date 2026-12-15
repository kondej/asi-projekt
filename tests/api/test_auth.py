from typing import Annotated, Any

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from asi_project.api.auth import API_KEY_HEADER_NAME, verify_api_key
from asi_project.api.schemas import HealthResponse, PredictRequest, PredictResponse
from asi_project.api.settings import ApiSettings, get_settings


def _valid_payload() -> dict[str, Any]:
    return {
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


def _make_test_app(settings: ApiSettings | None = None) -> FastAPI:
    app = FastAPI()

    @app.get("/healthz", response_model=HealthResponse)
    def healthz(
        current_settings: Annotated[ApiSettings, Depends(get_settings)],
    ) -> HealthResponse:
        return HealthResponse(
            status="ok",
            model_version="test-model",
            persistence=current_settings.persistence_mode,
        )

    @app.post(
        "/predict",
        response_model=PredictResponse,
        dependencies=[Depends(verify_api_key)],
    )
    def predict(payload: PredictRequest) -> PredictResponse:
        return PredictResponse(
            prediction=1 if payload.ProductRelated > 10 else 0,
            probability=0.8,
            model_version="test-model",
        )

    if settings is not None:
        app.dependency_overrides[get_settings] = lambda: settings

    return app


def test_healthz_is_accessible_without_api_key() -> None:
    app = _make_test_app(ApiSettings(_env_file=None, api_key="secret-key"))
    client = TestClient(app)

    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "model_version": "test-model",
        "persistence": "sql",
    }


def test_predict_returns_401_without_api_key() -> None:
    app = _make_test_app(ApiSettings(_env_file=None, api_key="secret-key"))
    client = TestClient(app)

    response = client.post("/predict", json=_valid_payload())
    assert response.status_code == 401


@pytest.mark.parametrize("bad_token", ["", "wrong-key", "secret-key "])
def test_predict_returns_401_for_invalid_api_key(bad_token: str) -> None:
    app = _make_test_app(ApiSettings(_env_file=None, api_key="secret-key"))
    client = TestClient(app)

    response = client.post(
        "/predict",
        json=_valid_payload(),
        headers={API_KEY_HEADER_NAME: bad_token},
    )
    assert response.status_code == 401


def test_predict_returns_401_when_server_api_key_is_unset() -> None:
    app = _make_test_app(ApiSettings(_env_file=None, api_key=""))
    client = TestClient(app)

    assert client.post("/predict", json=_valid_payload()).status_code == 401
    assert (
        client.post(
            "/predict",
            json=_valid_payload(),
            headers={API_KEY_HEADER_NAME: ""},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/predict",
            json=_valid_payload(),
            headers={API_KEY_HEADER_NAME: "anything"},
        ).status_code
        == 401
    )


def test_predict_succeeds_with_valid_api_key_and_rejects_bad_payload_with_422() -> None:
    app = _make_test_app(ApiSettings(_env_file=None, api_key="secret-key"))
    client = TestClient(app)
    headers = {API_KEY_HEADER_NAME: "secret-key"}

    ok = client.post("/predict", json=_valid_payload(), headers=headers)
    assert ok.status_code == 200
    assert ok.json() == {
        "prediction": 1,
        "probability": 0.8,
        "model_version": "test-model",
    }

    bad_payload = _valid_payload()
    bad_payload["PageValues"] = 10.0
    rejected = client.post("/predict", json=bad_payload, headers=headers)
    assert rejected.status_code == 422


def test_verify_api_key_reads_env_var_through_default_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("API_KEY", "env-secret")
    app = _make_test_app()
    client = TestClient(app)

    assert client.post("/predict", json=_valid_payload()).status_code == 401
    ok = client.post(
        "/predict",
        json=_valid_payload(),
        headers={API_KEY_HEADER_NAME: "env-secret"},
    )
    assert ok.status_code == 200
