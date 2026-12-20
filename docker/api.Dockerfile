# Obraz API (Sprint 4): FastAPI + model produkcyjny `ag_fast` (AutoGluon), bez Condy.
#
# Przed budowaniem pakiet modelu `production` musi leżeć w data/06_models/model_package/
# (model/ + metadata.json) — pobranie z W&B opisuje docker/README.md.
#
#   docker build -f docker/api.Dockerfile -t asi-api:s4 .
#
# Wersje bibliotek: requirements/api.txt (FastAPI, SQLAlchemy, AutoGluon z LightGBM i CatBoost
# jak w ADR-2) + constraints.txt (te same numpy/pandas/scikit-learn co w treningu).
# Sekrety (API_KEY) i adres bazy podajemy przy `docker run`, nigdy w obrazie.

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# LightGBM (backend AutoGluona) wymaga biblioteki OpenMP.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Zależności w osobnej warstwie — zmiana kodu nie wymusza ponownej instalacji AutoGluona.
COPY constraints.txt ./
COPY requirements/api.txt ./requirements/api.txt
RUN python -m pip install -r requirements/api.txt -c constraints.txt \
    && python -m pip check

# Pakiet projektu (bez zależności — są już zainstalowane wyżej).
COPY pyproject.toml README.md ./
COPY src/ ./src/
RUN python -m pip install --no-deps .

# Model produkcyjny jest częścią obrazu (ładowany raz przy starcie aplikacji).
COPY data/06_models/model_package/ /app/model/

# Użytkownik bez uprawnień roota; /data to punkt montowania wolumenu z bazą SQLite.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /data \
    && chown -R app:app /app /data
USER app

ENV PORT=8080 \
    MODEL_PATH=/app/model \
    PERSISTENCE_MODE=sql \
    DATABASE_URL=sqlite:////data/predictions.db

EXPOSE 8080

# Port z $PORT (wymóg Cloud Run); exec, aby uvicorn dostawał sygnały zatrzymania.
CMD ["sh", "-c", "exec uvicorn asi_project.api.main:app --host 0.0.0.0 --port ${PORT}"]
