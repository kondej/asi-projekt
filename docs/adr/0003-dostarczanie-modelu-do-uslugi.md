# ADR-3: Jak model trafia do usługi i obrazu?

- **Status:** proponowany
- **Sprint:** S4
- **Autor:** Dominik Lewandowski
- **Recenzent:** Piotr Kondej

## Kontekst

W Sprincie 3 wybraliśmy model `ag_fast` i opublikowaliśmy go jako pakiet (`model/` + `metadata.json`) w W&B pod aliasem `production` (ADR-2). W Sprincie 4 usługa FastAPI działa w kontenerze Docker, ładuje model raz przy starcie (`load_model_package`) i nie uruchamia treningu ani Kedro. Trzeba zdecydować, w którym momencie pakiet modelu trafia do kontenera.

## Rozważone opcje

1. Opcja A: pakiet modelu jest częścią obrazu. Przed `docker build` pobieramy artefakt `production` z W&B do `data/06_models/model_package`, a Dockerfile kopiuje go do `/app/model`.
2. Opcja B: obraz zawiera tylko kod i biblioteki, a przy starcie kontenera usługa pobiera artefakt `production` z W&B.
3. Opcja C: pakiet modelu leży poza obrazem na wolumenie lub w zewnętrznym storage i jest montowany do kontenera.

## Decyzja

Wybieramy Opcję A: model jest częścią obrazu. Pakiet jest mały (`3.08 MB`), więc nie powiększa obrazu w istotny sposób, a start kontenera nie zależy od sieci ani od dostępu do W&B. Wersja modelu jest związana z konkretnym obrazem, więc wynik `/healthz` (`model_version`) wskazuje dokładnie to, co działa. Kontener startuje w kilka sekund i mieści się w niewielkim limicie pamięci.

| Wielkość | Wartość | Skąd pochodzi |
|---|---|---|
| Rozmiar pakietu modelu | `3.08 MB` | ADR-2, `docs/model_card.md` |
| Rozmiar obrazu `asi-api:s4` | `1 688 135 024 B` (ok. `1.69 GB`, po kompresji `400 MB`) | `docker image inspect` |
| Czas budowy obrazu (czysty build) | `2 min 12 s`, w tym kopiowanie pakietu modelu `0.9 s` | `time docker build` |
| Czas startu kontenera do pierwszej odpowiedzi `/healthz` | `4.16 s` | pomiar od `docker run` do pierwszego `200` |
| Pamięć kontenera po starcie i po smoke | `178.5 MiB` | `docker stats` |
| Najniższy limit pamięci, przy którym smoke przechodzi | `176 MiB` (zużycie `173.6 MiB`); przy `160 MiB` kontener zostaje ubity (OOM) | `docker run --memory` z `--memory-swap` równym limitowi |

Pomiary wykonane w GitHub Codespaces (2 vCPU, `linux/amd64`, `python:3.11-slim`) na pakiecie `online_shoppers-model:production` (wersja `v2` w W&B) i z wspólnym smoke testem `scripts/smoke_api.py` w trybie `sql`.

## Odrzucone alternatywy

Opcję B odrzuciliśmy, bo pobieranie przy starcie wymaga w działającym kontenerze dostępu do sieci i klucza W&B jako sekretu, a każdy start zależy od dostępności W&B. Dokłada też możliwość, że dwie instancje tej samej wersji obrazu załadują różne modele, gdy alias `production` zostanie w międzyczasie przesunięty. Czasu pobierania nie mierzyliśmy, bo już przy pakiecie `3.08 MB` zysk z tej opcji jest niewielki, a koszt w sekretach i niezawodności jest realny.

Opcję C odrzuciliśmy, bo dodaje osobny element infrastruktury (wolumen lub storage z modelem) i zależność od jego zawartości w chwili startu, a nie daje nic poza możliwością podmiany modelu bez nowego obrazu, której na tym etapie nie potrzebujemy.

## Konsekwencje

Ułatwia: usługa działa bez sieci i bez sekretów W&B w kontenerze, start jest krótki i przewidywalny, a obraz jednoznacznie określa wersję modelu. Utrudnia: zmiana modelu wymaga nowego budowania obrazu, a pakiet trzeba pobrać z W&B do `data/06_models/model_package` przed budowaniem (obecnie ręcznie, poza obrazem i poza repozytorium). Obraz jest duży (`1.69 GB`), głównie przez AutoGluona z LightGBM i CatBoost.

Co dalej: w S5 `docker compose` musi budować obraz z pakietem w kontekście budowania, a pobranie artefaktu warto zautomatyzować (klucz W&B tylko na etapie budowania, nigdy w obrazie). W S6 limit pamięci usługi w Cloud Run ustawiamy z zapasem ponad zmierzone minimum `176 MiB`, np. `512 MiB`, a rozmiar obrazu wpływa na pobieranie z Artifact Registry. SQLite na wolumenie traktujemy jako rozwiązanie lokalne S4, nie docelowe w chmurze. Ten ADR uzupełnimy w S5 (stan i konfiguracja w systemie wielousługowym) i sfinalizujemy w S6 (sekrety, cloud persistence, deployment).

## Historia

| Data | Zmiana |
|---|---|
| 2026-12-21 | utworzenie (szkic S4) |
