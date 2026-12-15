"""Warstwa zapisu predykcji (persistence) z trybami `sql` i `disabled`.

Endpoint woła tylko `save()`; szczegóły SQL zostają w tym module.
"""

from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy import JSON, DateTime, Float, Integer, String, create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

from asi_project.api.settings import ApiSettings, PersistenceMode


class Base(DeclarativeBase):
    pass


class PredictionRecord(Base):
    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    prediction: Mapped[int] = mapped_column(Integer, nullable=False)
    probability: Mapped[float] = mapped_column(Float, nullable=False)
    model_version: Mapped[str] = mapped_column(String(255), nullable=False)


class PredictionRepository(Protocol):
    mode: PersistenceMode

    def save(
        self,
        *,
        payload: Mapping[str, Any],
        prediction: int,
        probability: float,
        model_version: str,
    ) -> None: ...

    def count(self) -> int: ...

    def dispose(self) -> None: ...


class DisabledPredictionRepository:
    """Tryb `disabled`: ten sam interfejs, nic nie jest zapisywane."""

    mode: PersistenceMode = "disabled"

    def save(
        self,
        *,
        payload: Mapping[str, Any],
        prediction: int,
        probability: float,
        model_version: str,
    ) -> None:
        return None

    def count(self) -> int:
        return 0

    def dispose(self) -> None:
        return None


class SqlPredictionRepository:
    """Tryb `sql`: zapis rekordów do bazy wskazanej przez `database_url` (SQLAlchemy)."""

    mode: PersistenceMode = "sql"

    def __init__(self, database_url: str) -> None:
        url = make_url(database_url)
        connect_args: dict[str, Any] = {}
        engine_kwargs: dict[str, Any] = {}
        if url.get_backend_name() == "sqlite":
            connect_args["check_same_thread"] = False
            if url.database in (None, "", ":memory:"):
                engine_kwargs["poolclass"] = StaticPool
            else:
                Path(url.database).parent.mkdir(parents=True, exist_ok=True)
        self._engine = create_engine(url, connect_args=connect_args, **engine_kwargs)
        self._session_factory = sessionmaker(bind=self._engine, expire_on_commit=False)
        Base.metadata.create_all(self._engine)

    def save(
        self,
        *,
        payload: Mapping[str, Any],
        prediction: int,
        probability: float,
        model_version: str,
    ) -> None:
        record = PredictionRecord(
            timestamp=datetime.now(UTC),
            payload=dict(payload),
            prediction=int(prediction),
            probability=float(probability),
            model_version=model_version,
        )
        with self._session_factory() as session:
            session.add(record)
            session.commit()

    def count(self) -> int:
        with self._session_factory() as session:
            return session.scalar(select(func.count()).select_from(PredictionRecord)) or 0

    def dispose(self) -> None:
        self._engine.dispose()


def create_repository(mode: PersistenceMode, database_url: str) -> PredictionRepository:
    if mode == "sql":
        return SqlPredictionRepository(database_url)
    if mode == "disabled":
        return DisabledPredictionRepository()
    raise ValueError(f"Nieznany tryb persistence: {mode!r}.")


def create_repository_from_settings(settings: ApiSettings) -> PredictionRepository:
    return create_repository(settings.persistence_mode, settings.database_url)
