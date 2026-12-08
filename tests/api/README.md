# tests/api

> Sprint 4: testy przygotowuje zespół. To wskazówki, nie gotowe rozwiązanie.

Testy API bez prawdziwego modelu i bez prawdziwej bazy (wstrzykiwanie zależności):
błąd walidacji 422, brak lub zły token 401, zapis przez repository na tymczasowej bazie
oraz tryb persistence `disabled`.


Po utworzeniu aplikacji użyjcie `fastapi.testclient.TestClient` (zależność HTTPX jest
w `requirements/preflight-s4.txt`). Testy nie wymagają konta W&B ani pełnych danych:

- podstawcie lekki model testowy i używajcie tymczasowej bazy SQLite dla `sql`;
- sprawdźcie `GET /healthz` bez tokenu;
- sprawdźcie `POST /predict`: 200 dla poprawnego żądania, 422 dla błędnego wejścia,
  401 dla brakującego i błędnego tokenu;
- sprawdźcie schemat predykcji i zapis rekordu tylko w trybie `sql`;
- potwierdźcie działanie `disabled` bez zapisu;
- sprawdźcie, że model nie jest wczytywany ponownie przy każdym żądaniu.

Uruchomienie po napisaniu testów: `pytest tests/api`.
Osobno wykonajcie rzeczywisty smoke kontenera z modelem i SQLite — opis w
`docs/sprints/SPRINT_4.md`.
