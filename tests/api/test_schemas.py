import math
from typing import Any

import pytest
from pydantic import ValidationError

from asi_project.api.schemas import HealthResponse, PredictRequest, PredictResponse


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


def test_predict_request_matches_online_shoppers_allowed_features(project) -> None:
    expected = list(project.contract.allowed_features)
    actual = list(PredictRequest.model_fields.keys())
    assert len(actual) == 16
    assert actual == expected
    assert project.contract.target not in actual
    for excluded in project.contract.excluded_features:
        assert excluded not in actual


def test_predict_request_accepts_valid_payload_and_sample_rows(project) -> None:
    parsed = PredictRequest(**_valid_payload())
    assert parsed.Administrative == 2
    assert parsed.Month == "Nov"
    assert parsed.Weekend is False

    payload_for_norm = _valid_payload()
    payload_for_norm["Month"] = " June "
    payload_for_norm["VisitorType"] = " New_Visitor "
    assert PredictRequest(**payload_for_norm).Month == " June "

    allowed = list(project.contract.allowed_features)
    for row in project.sample.loc[:, allowed].head(20).to_dict(orient="records"):
        PredictRequest(**row)


@pytest.mark.parametrize("missing_field", list(PredictRequest.model_fields.keys()))
def test_predict_request_rejects_missing_required_field(missing_field: str) -> None:
    payload = _valid_payload()
    payload.pop(missing_field)
    with pytest.raises(ValidationError):
        PredictRequest(**payload)


@pytest.mark.parametrize(
    ("extra_field", "extra_value"),
    [
        ("Revenue", True),
        ("PageValues", 12.5),
        ("unknown_field", 1),
    ],
)
def test_predict_request_rejects_target_excluded_and_extra_fields(
    extra_field: str,
    extra_value: Any,
) -> None:
    payload = _valid_payload()
    payload[extra_field] = extra_value
    with pytest.raises(ValidationError):
        PredictRequest(**payload)


@pytest.mark.parametrize(
    ("field", "bad_value"),
    [
        ("Administrative", -1),
        ("Administrative", 1.5),
        ("Administrative", "2"),
        ("Administrative", True),
        ("Administrative_Duration", -0.1),
        ("Administrative_Duration", "45.5"),
        ("Administrative_Duration", True),
        ("Administrative_Duration", math.nan),
        ("Administrative_Duration", math.inf),
        ("Informational", -1),
        ("ProductRelated", 3.2),
        ("BounceRates", -0.01),
        ("BounceRates", 1.01),
        ("ExitRates", 1.5),
        ("SpecialDay", -0.2),
        ("SpecialDay", 1.2),
        ("Month", "InvalidMonth"),
        ("Month", "   "),
        ("Month", 11),
        ("OperatingSystems", 0),
        ("OperatingSystems", "2"),
        ("Browser", -1),
        ("Region", 0),
        ("TrafficType", 0),
        ("VisitorType", "Guest"),
        ("VisitorType", ""),
        ("VisitorType", 1),
        ("Weekend", "true"),
        ("Weekend", 1),
        ("Weekend", 0),
    ],
)
def test_predict_request_rejects_invalid_types_and_ranges(field: str, bad_value: Any) -> None:
    payload = _valid_payload()
    payload[field] = bad_value
    with pytest.raises(ValidationError):
        PredictRequest(**payload)


def test_predict_response_validation() -> None:
    valid = PredictResponse(prediction=1, probability=0.73, model_version="ag_fast:v1")
    assert valid.prediction == 1
    assert valid.probability == pytest.approx(0.73)
    assert valid.model_version == "ag_fast:v1"

    for bad_kwargs in [
        {"prediction": 2, "probability": 0.5, "model_version": "v1"},
        {"prediction": True, "probability": 0.5, "model_version": "v1"},
        {"prediction": 0, "probability": 1.1, "model_version": "v1"},
        {"prediction": 0, "probability": -0.1, "model_version": "v1"},
        {"prediction": 0, "probability": math.nan, "model_version": "v1"},
        {"prediction": 0, "probability": 0.5, "model_version": "   "},
        {"prediction": 0, "probability": 0.5, "model_version": "v1", "extra": 1},
    ]:
        with pytest.raises(ValidationError):
            PredictResponse(**bad_kwargs)


def test_health_response_validation() -> None:
    ok_sql = HealthResponse(status="ok", model_version="ag_fast:v1", persistence="sql")
    assert ok_sql.model_dump() == {
        "status": "ok",
        "model_version": "ag_fast:v1",
        "persistence": "sql",
    }

    ok_disabled = HealthResponse(model_version="ag_fast:v1", persistence="disabled")
    assert ok_disabled.status == "ok"
    assert ok_disabled.persistence == "disabled"

    for bad_kwargs in [
        {"status": "down", "model_version": "v1", "persistence": "sql"},
        {"status": "ok", "model_version": "", "persistence": "sql"},
        {"status": "ok", "model_version": "v1", "persistence": "postgres"},
        {"status": "ok", "model_version": "v1", "persistence": "sql", "extra": True},
    ]:
        with pytest.raises(ValidationError):
            HealthResponse(**bad_kwargs)
