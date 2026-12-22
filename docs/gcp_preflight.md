# Pre-flight GCP — Sprint 4

Wynik sprawdzenia dostępu zespołu do GCP przed Sprintami 5–6 (issue #54).
Zakres: minimum z `docs/sprints/SPRINT_4.md`, sekcja „Pre-flight GCP”.

- **Data:** 2026-12-22
- **Wykonał:** Dominik Lewandowski
- **Projekt GCP:** `asi-projekt-s4`
- **Region Artifact Registry:** `europe-central2`

## Wyniki

| Sprawdzenie | Wynik | Jak sprawdzone |
|---|---|---|
| Logowanie kontem studenckim | OK | `gcloud auth login`, `gcloud auth list` |
| Dostęp do projektu GCP | OK | `gcloud projects list` |
| Wymagane API (`run`, `artifactregistry`, `secretmanager`, `logging`) | OK, wszystkie włączone | `gcloud services list --enabled` |
| Role w projekcie | Dominik: Owner, Piotr i Denys: Editor | `gcloud projects get-iam-policy` |
| Dostęp do Artifact Registry | OK, repozytorium `asi-api` (format Docker) | `gcloud artifacts repositories list` |
| Test techniczny: push obrazu `linux/amd64` | OK, `preflight-hello:test` | `docker push`, `gcloud artifacts docker images list` |
| Brak sekretów w repozytorium | OK, w repo jest tylko `.env.example` | przeszukanie nazw plików i historii `main` pod kątem kluczy |

## Docker Compose

| Osoba | `docker compose version` |
|---|---|
| Dominik Lewandowski |
| Piotr Kondej |
| Denys Demydovskyi |

## Co z tego wynika dla Sprintów 5–6

- Obrazy wypychamy do `europe-central2-docker.pkg.dev/asi-projekt-s4/asi-api`.
- Przed wdrożeniem w Sprincie 6 trzeba sprawdzić punkty z listy niesprawdzonych elementów.
