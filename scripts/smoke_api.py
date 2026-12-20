"""Wspólny smoke test działającego API (Sprinty 4–6)

Ścieżka:
    GET /healthz (bez tokenu, kontrola schematu i trybu persistence)
    → POST /predict bez tokenu (oczekiwane 401)
    → POST /predict ze złym tokenem (oczekiwane 401)
    → POST /predict z poprawnym X-API-Key (oczekiwane 200 i zgodność ze schematem odpowiedzi)
    → w trybie `sql` z podanym --sqlite-path potwierdzenie przyrostu rekordu w tabeli `predictions`;
      w trybie `disabled` brak zapisu jest poprawnym zachowaniem.

Użycie:
    python scripts/smoke_api.py --url http://127.0.0.1:8000 --api-key <klucz> \
        --sqlite-path ./data/predictions.db

    lub przez zmienne środowiskowe API_URL, API_KEY i opcjonalnie SQLITE_PATH:
    python scripts/smoke_api.py

Kody wyjścia: 0 — OK, 1 — błąd połączenia, odpowiedzi, walidacji lub zapisu w bazie.
"""

import argparse
import contextlib
import json
import math
import os
import sqlite3
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

API_KEY_HEADER = "X-API-Key"
VALID_PERSISTENCE_MODES = frozenset({"sql", "disabled"})
HEALTH_KEYS = frozenset({"status", "model_version", "persistence"})
PREDICT_KEYS = frozenset({"prediction", "probability", "model_version"})
PREDICTIONS_TABLE = "predictions"
DEFAULT_URL = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT = 30.0
EXIT_OK, EXIT_FAILED = 0, 1

DEFAULT_PAYLOAD: dict[str, Any] = {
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


class SmokeError(RuntimeError):
    """Smoke API nie przeszedł."""


def _normalize_base_url(url: str) -> str:
    base = url.strip().rstrip("/")
    if not base.startswith(("http://", "https://")):
        raise SmokeError(
            f"Niepoprawny URL usługi {url!r}: oczekiwano prefiksu http:// lub https://."
        )
    return base


def _http_request(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> tuple[int, str]:
    req_headers = dict(headers or {})
    data: bytes | None = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=data, headers=req_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace") if error.fp else ""
        return error.code, body
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise SmokeError(f"Błąd połączenia z {method} {url}: {error}") from error


def _parse_json_object(body: str, context: str) -> dict[str, Any]:
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as error:
        raise SmokeError(
            f"{context}: odpowiedź nie jest poprawnym JSON ({error}): {body!r}"
        ) from error
    if not isinstance(parsed, dict):
        raise SmokeError(f"{context}: oczekiwano obiektu JSON, otrzymano {type(parsed).__name__}.")
    return parsed


def _is_non_blank_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_health_response(payload: dict[str, Any]) -> tuple[str, str]:
    keys = set(payload.keys())
    if keys != HEALTH_KEYS:
        raise SmokeError(
            f"/healthz: niezgodny schemat odpowiedzi; oczekiwano {sorted(HEALTH_KEYS)}, "
            f"otrzymano {sorted(keys)}."
        )
    if payload["status"] != "ok":
        raise SmokeError(f"/healthz: oczekiwano status='ok', otrzymano {payload['status']!r}.")
    model_version = payload["model_version"]
    if not _is_non_blank_str(model_version):
        raise SmokeError(f"/healthz: niepoprawna wartość model_version={model_version!r}.")
    persistence = payload["persistence"]
    if persistence not in VALID_PERSISTENCE_MODES:
        raise SmokeError(
            f"/healthz: niepoprawny tryb persistence={persistence!r}; "
            f"dozwolone: {sorted(VALID_PERSISTENCE_MODES)}."
        )
    return model_version, persistence


def validate_predict_response(
    payload: dict[str, Any],
    expected_model_version: str,
) -> tuple[int, float, str]:
    keys = set(payload.keys())
    if keys != PREDICT_KEYS:
        raise SmokeError(
            f"/predict: niezgodny schemat odpowiedzi; oczekiwano {sorted(PREDICT_KEYS)}, "
            f"otrzymano {sorted(keys)}."
        )
    prediction = payload["prediction"]
    if isinstance(prediction, bool) or not isinstance(prediction, int) or prediction not in (0, 1):
        raise SmokeError(f"/predict: prediction musi być int 0 lub 1, otrzymano {prediction!r}.")

    probability = payload["probability"]
    if (
        isinstance(probability, bool)
        or not isinstance(probability, int | float)
        or not math.isfinite(probability)
        or not (0.0 <= float(probability) <= 1.0)
    ):
        raise SmokeError(
            f"/predict: probability musi być liczbą z zakresu [0, 1], otrzymano {probability!r}."
        )

    model_version = payload["model_version"]
    if not _is_non_blank_str(model_version):
        raise SmokeError(f"/predict: niepoprawna wartość model_version={model_version!r}.")
    if model_version != expected_model_version:
        raise SmokeError(
            f"/predict: model_version={model_version!r} różni się od /healthz "
            f"({expected_model_version!r})."
        )
    return prediction, float(probability), model_version


def _open_sqlite_readonly(db_path: Path) -> sqlite3.Connection:
    if not db_path.is_file():
        raise SmokeError(f"Plik bazy SQLite nie istnieje: {db_path}")
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    try:
        return sqlite3.connect(uri, uri=True, timeout=5.0)
    except sqlite3.Error as error:
        raise SmokeError(f"Nie można otworzyć bazy SQLite {db_path}: {error}") from error


def _sqlite_table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def read_sqlite_count(db_path: Path) -> int:
    try:
        with contextlib.closing(_open_sqlite_readonly(db_path)) as conn:
            if not _sqlite_table_exists(conn, PREDICTIONS_TABLE):
                raise SmokeError(
                    f"W bazie SQLite {db_path} brakuje tabeli {PREDICTIONS_TABLE!r}."
                )
            row = conn.execute(f"SELECT COUNT(*) FROM {PREDICTIONS_TABLE}").fetchone()
            return int(row[0]) if row is not None else 0
    except sqlite3.Error as error:
        raise SmokeError(f"Błąd odczytu liczby rekordów z {db_path}: {error}") from error


def read_sqlite_latest_prediction(db_path: Path) -> tuple[int, float, str]:
    try:
        with contextlib.closing(_open_sqlite_readonly(db_path)) as conn:
            row = conn.execute(
                f"SELECT prediction, probability, model_version "
                f"FROM {PREDICTIONS_TABLE} ORDER BY id DESC LIMIT 1"
            ).fetchone()
            if row is None:
                raise SmokeError(
                    f"Tabela {PREDICTIONS_TABLE!r} w {db_path} jest pusta po wykonaniu /predict."
                )
            return int(row[0]), float(row[1]), str(row[2])
    except sqlite3.Error as error:
        raise SmokeError(f"Błąd odczytu ostatniego rekordu z {db_path}: {error}") from error


def _invalid_token(valid_api_key: str) -> str:
    candidate = "invalid-smoke-token"
    if candidate == valid_api_key:
        return f"{valid_api_key}-invalid"
    return candidate


def run_smoke(
    *,
    base_url: str,
    api_key: str,
    sqlite_path: Path | None = None,
    expected_persistence: str | None = None,
    payload: dict[str, Any] = DEFAULT_PAYLOAD,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    url = _normalize_base_url(base_url)
    if not api_key or not api_key.strip():
        raise SmokeError("Brak API_KEY: przekaż --api-key lub ustaw zmienną środowiskową API_KEY.")

    status, body = _http_request("GET", f"{url}/healthz", timeout=timeout)
    if status != 200:
        raise SmokeError(f"GET /healthz zwróciło HTTP {status} (oczekiwano 200): {body!r}")
    health = _parse_json_object(body, "GET /healthz")
    model_version, persistence = validate_health_response(health)
    if expected_persistence is not None and persistence != expected_persistence:
        raise SmokeError(
            f"/healthz: persistence={persistence!r}, oczekiwano {expected_persistence!r}."
        )
    print(
        f"[OK] GET /healthz → status=ok, model_version={model_version}, persistence={persistence}"
    )

    status, body = _http_request(
        "POST",
        f"{url}/predict",
        json_body=payload,
        timeout=timeout,
    )
    if status != 401:
        raise SmokeError(
            f"POST /predict bez tokenu zwróciło HTTP {status} (oczekiwano 401): {body!r}"
        )
    print("[OK] POST /predict bez tokenu → HTTP 401")

    status, body = _http_request(
        "POST",
        f"{url}/predict",
        headers={API_KEY_HEADER: _invalid_token(api_key)},
        json_body=payload,
        timeout=timeout,
    )
    if status != 401:
        raise SmokeError(
            f"POST /predict ze złym tokenem zwróciło HTTP {status} (oczekiwano 401): {body!r}"
        )
    print("[OK] POST /predict ze złym tokenem → HTTP 401")

    before_count: int | None = None
    if persistence == "sql" and sqlite_path is not None:
        before_count = read_sqlite_count(sqlite_path)
    elif persistence == "disabled" and sqlite_path is not None and sqlite_path.is_file():
        with contextlib.closing(_open_sqlite_readonly(sqlite_path)) as conn:
            if _sqlite_table_exists(conn, PREDICTIONS_TABLE):
                row = conn.execute(f"SELECT COUNT(*) FROM {PREDICTIONS_TABLE}").fetchone()
                before_count = int(row[0]) if row is not None else 0

    status, body = _http_request(
        "POST",
        f"{url}/predict",
        headers={API_KEY_HEADER: api_key},
        json_body=payload,
        timeout=timeout,
    )
    if status != 200:
        raise SmokeError(
            f"POST /predict z poprawnym tokenem zwróciło HTTP {status} (oczekiwano 200): {body!r}"
        )
    predict_data = _parse_json_object(body, "POST /predict")
    prediction, probability, pred_model_version = validate_predict_response(
        predict_data,
        expected_model_version=model_version,
    )
    print(
        f"[OK] POST /predict z poprawnym tokenem → prediction={prediction}, "
        f"probability={probability:.6f}, model_version={pred_model_version}"
    )

    # 6. Weryfikacja persistence
    delta: int | None = None
    if persistence == "sql":
        if sqlite_path is not None:
            assert before_count is not None
            after_count = read_sqlite_count(sqlite_path)
            delta = after_count - before_count
            if delta != 1:
                raise SmokeError(
                    f"Tryb sql: oczekiwano przyrostu rekordów o 1 w {sqlite_path}, "
                    f"otrzymano {delta} (przed={before_count}, po={after_count})."
                )
            db_pred, db_prob, db_ver = read_sqlite_latest_prediction(sqlite_path)
            if (
                db_pred != prediction
                or not math.isclose(db_prob, probability, rel_tol=1e-9, abs_tol=1e-9)
                or db_ver != pred_model_version
            ):
                raise SmokeError(
                    "Tryb sql: ostatni rekord w bazie nie zgadza się z odpowiedzią /predict: "
                    f"db=({db_pred}, {db_prob}, {db_ver!r}), "
                    f"api=({prediction}, {probability}, {pred_model_version!r})."
                )
            print(
                f"[OK] Persistence sql: rekord zapisany w {sqlite_path} "
                f"(przed={before_count}, po={after_count}, delta=+{delta})"
            )
        else:
            print(
                "[INFO] Persistence sql: brak --sqlite-path, pominięto lokalną weryfikację SQLite."
            )
    else:
        if before_count is not None and sqlite_path is not None:
            after_count = read_sqlite_count(sqlite_path)
            delta = after_count - before_count
            if delta != 0:
                raise SmokeError(
                    f"Tryb disabled: oczekiwano braku zapisu w {sqlite_path}, "
                    f"otrzymano delta={delta} (przed={before_count}, po={after_count})."
                )
            print(
                f"[OK] Persistence disabled: brak zapisu w {sqlite_path} "
                f"(przed={before_count}, po={after_count})"
            )
        else:
            print("[OK] Persistence disabled: brak wymogu zapisu rekordu.")

    return {
        "model_version": model_version,
        "persistence": persistence,
        "prediction": prediction,
        "probability": probability,
        "sqlite_delta": delta,
    }


def _build_parser() -> argparse.ArgumentParser:
    env_sqlite = os.environ.get("SQLITE_PATH")
    parser = argparse.ArgumentParser(description="Smoke test działającego API (S4–S6).")
    parser.add_argument(
        "--url",
        default=os.environ.get("API_URL", DEFAULT_URL),
        help=f"Bazowy URL usługi (domyślnie API_URL lub {DEFAULT_URL}).",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("API_KEY", ""),
        help="Poprawny token X-API-Key (domyślnie zmienna środowiskowa API_KEY).",
    )
    parser.add_argument(
        "--sqlite-path",
        type=Path,
        default=Path(env_sqlite) if env_sqlite else None,
        help="Opcjonalna ścieżka do pliku SQLite (domyślnie zmienna SQLITE_PATH).",
    )
    parser.add_argument(
        "--expected-persistence",
        choices=sorted(VALID_PERSISTENCE_MODES),
        default=None,
        help="Opcjonalny oczekiwany tryb persistence zwrócony przez /healthz.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT,
        help=f"Limit czasu pojedynczego żądania HTTP w sekundach (domyślnie {DEFAULT_TIMEOUT}).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        run_smoke(
            base_url=args.url,
            api_key=args.api_key,
            sqlite_path=args.sqlite_path,
            expected_persistence=args.expected_persistence,
            timeout=args.timeout,
        )
    except SmokeError as error:
        print(f"SMOKE NIEUDANY: {error}", file=sys.stderr)
        return EXIT_FAILED
    print("SMOKE OK")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
