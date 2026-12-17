import json
import logging
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

import pandas as pd
from fastapi import Depends, FastAPI, Request

from asi_project.api.auth import verify_api_key
from asi_project.api.repository import PredictionRepository, create_repository_from_settings
from asi_project.api.schemas import HealthResponse, PredictRequest, PredictResponse
from asi_project.api.settings import ApiSettings, get_settings
from asi_project.model_package import (
    ModelPackage,
    load_model_package,
    predict_from_package,
    validate_prediction_output,
)

PREDICTION_LOGGER_NAME = "asi_project.api.predictions"


def _get_prediction_logger() -> logging.Logger:
    logger = logging.getLogger(PREDICTION_LOGGER_NAME)
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    return logger


prediction_logger = _get_prediction_logger()


def resolve_model_version(package: ModelPackage) -> str:
    explicit_version = package.metadata.get("model_version")
    if isinstance(explicit_version, str) and explicit_version.strip():
        return explicit_version.strip()

    model_name = str(package.metadata.get("model_name", "")).strip()
    git_sha = str(package.metadata.get("git_sha", "")).strip()
    short_sha = git_sha[:7] if git_sha and git_sha != "unknown" else ""

    if model_name and short_sha:
        return f"{model_name}:{short_sha}"
    if model_name:
        return model_name
    if short_sha:
        return short_sha
    return "unknown"


def _resolve_settings(app: FastAPI) -> ApiSettings:
    provider = app.dependency_overrides.get(get_settings, get_settings)
    return provider()


def get_model_package(request: Request) -> ModelPackage:
    package: ModelPackage | None = getattr(request.app.state, "model_package", None)
    if package is None:
        raise RuntimeError("Model package is not loaded.")
    return package


def get_repository(request: Request) -> PredictionRepository:
    repository: PredictionRepository | None = getattr(request.app.state, "repository", None)
    if repository is None:
        raise RuntimeError("Prediction repository is not initialized.")
    return repository


def _log_prediction(
    *,
    prediction: int,
    probability: float,
    model_version: str,
    persistence: str,
    latency_ms: float,
) -> None:
    record = {
        "event": "prediction",
        "severity": "INFO",
        "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "endpoint": "/predict",
        "model_version": model_version,
        "prediction": prediction,
        "probability": probability,
        "persistence": persistence,
        "latency_ms": latency_ms,
    }
    prediction_logger.info(json.dumps(record, ensure_ascii=False))


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    need_model = get_model_package not in app.dependency_overrides
    need_repository = get_repository not in app.dependency_overrides
    settings = _resolve_settings(app) if (need_model or need_repository) else None
    loaded_model = False
    created_repository: PredictionRepository | None = None

    try:
        if need_model and settings is not None:
            app.state.model_package = load_model_package(settings.model_path)
            loaded_model = True

        if need_repository and settings is not None:
            created_repository = create_repository_from_settings(settings)
            app.state.repository = created_repository

        yield
    finally:
        if created_repository is not None:
            created_repository.dispose()
            if getattr(app.state, "repository", None) is created_repository:
                delattr(app.state, "repository")
        if loaded_model and hasattr(app.state, "model_package"):
            delattr(app.state, "model_package")


def create_app() -> FastAPI:
    application = FastAPI(title="ASI Prediction API", lifespan=lifespan)

    @application.get("/healthz", response_model=HealthResponse)
    def healthz(
        package: Annotated[ModelPackage, Depends(get_model_package)],
        repository: Annotated[PredictionRepository, Depends(get_repository)],
    ) -> HealthResponse:
        return HealthResponse(
            status="ok",
            model_version=resolve_model_version(package),
            persistence=repository.mode,
        )

    @application.post(
        "/predict",
        response_model=PredictResponse,
        dependencies=[Depends(verify_api_key)],
    )
    def predict(
        payload: PredictRequest,
        package: Annotated[ModelPackage, Depends(get_model_package)],
        repository: Annotated[PredictionRepository, Depends(get_repository)],
    ) -> PredictResponse:
        started_at = time.perf_counter()
        raw_payload = payload.model_dump()
        result = predict_from_package(package, pd.DataFrame([raw_payload]))
        validate_prediction_output(result, 1)

        prediction = int(result["prediction"].iloc[0])
        probability = float(result["probability"].iloc[0])
        model_version = resolve_model_version(package)

        repository.save(
            payload=raw_payload,
            prediction=prediction,
            probability=probability,
            model_version=model_version,
        )

        latency_ms = round((time.perf_counter() - started_at) * 1000.0, 2)
        _log_prediction(
            prediction=prediction,
            probability=probability,
            model_version=model_version,
            persistence=repository.mode,
            latency_ms=latency_ms,
        )

        return PredictResponse(
            prediction=prediction,
            probability=probability,
            model_version=model_version,
        )

    return application


app = create_app()
