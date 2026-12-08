# Porównanie modeli — Sprint 3

Porównanie na zbiorze testowym `online_shoppers` (`n_test = 2441`, `data_mode = full`, `git_sha = d3841c0`).
Źródło pomiarów: `data/08_reporting/experiment_comparison.csv` (czas i pamięć RSS mierzone w odizolowanym procesie przez `psutil.Process().memory_info().rss`) oraz runy w W&B.

| Model | Format | F1 (główna) | Precision | Recall | Accuracy | Czas predykcji (2441 wierszy) | Czas ładowania | Rozmiar pakietu | Pamięć procesu (RSS) |
|---|---|---|---|---|---|---|---|---|---|
| `logistic_regression` | `sklearn-joblib` | `0.0728` | `0.5000` | `0.0393` | `0.8435` | `15.36 ms` | `2.00 ms` | `8.30 KB` | `150.68 MB` |
| `ag_fast` | `autogluon` | `0.4099` | `0.3286` | `0.5445` | `0.7546` | `49.72 ms` | `478.28 ms` | `3.08 MB` | `178.82 MB` |
| `ag_good` | `autogluon` | `0.4153` | `0.3223` | `0.5838` | `0.7427` | `66.32 ms` | `518.38 ms` | `82.46 MB` | `178.86 MB` |

## Wybór modelu produkcyjnego

Wybrany wariant: `ag_fast` (`autogluon`, `presets=medium_quality`, `GBM` i `CAT`, `time_limit=30s`).

Względem `logistic_regression` podnosi F1 z `0.0728` do `0.4099` i recall z `3.93%` do `54.45%` przy umiarkowanym wzroście pamięci RSS procesu (`178.82 MB` vs `150.68 MB`) i rozmiarze pakietu `3.08 MB`. Względem `ag_good` ma minimalnie niższe F1 (`0.4099` vs `0.4153`, różnica `0.0054`), ale jest szybszy w predykcji (`49.72 ms` vs `66.32 ms`), ma wyższy precision (`0.3286` vs `0.3223`) i zajmuje ponad dwadzieścia sześć razy mniej miejsca na dysku (`3.08 MB` vs `82.46 MB`).
