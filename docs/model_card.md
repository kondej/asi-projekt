# Model Card

> Minimalna Model Card wypełniona w Sprincie 3 dla wybranego modelu produkcyjnego (`ag_fast`); do aktualizacji w Sprincie 6.

## Model

- **Typ modelu i jego wersja (alias `production` w W&B):** `ag_fast` — AutoGluon `TabularPredictor` (`presets="medium_quality"`, modele `GBM` [LightGBM] i `CAT` [CatBoost], `time_limit=30s`, `eval_metric="f1"`), format pakietu `autogluon` (`model/` + `metadata.json`), publikowany jako W&B Artifact `online_shoppers-model` z aliasem `production`.
- **Data utworzenia i autor runu:** `2026-12-07` (`created_at: 2026-12-07T17:56:21+00:00` w `metadata.json`; pierwotna publikacja artefaktu w Sprincie 3: `2026-11-26`), autor runu: Piotr Kondej (`@kondej`, zespół: Piotr Kondej, Denys Demydovskyi, Dominik Lewandowski).

## Przeznaczenie

- **Problem (`binary classification`) i klasa pozytywna:** Przewidywanie, czy sesja w sklepie internetowym zakończy się zakupem (`Revenue`), klasa pozytywna: `true` (kodowana jako `1`, udział w zbiorze: `15,5%`, tj. `1 908 / 12 330` sesji).
- **Użytkownik systemu i decyzja, którą wspiera model:** System e-commerce; wspiera decyzję o wyświetleniu pop-upu z rabatem, aby zapobiec opuszczeniu sklepu bez zakupu.
- **Zastosowania, do których model nie jest przeznaczony:** Nie jest przeznaczony do decyzji finansowych ani kredytowych, profilowania wrażliwego, ani do danych niespełniających kontraktu 16 cech `online_shoppers` (w szczególności nie wolno przekazywać wykluczonej cechy `PageValues`).

## Dane

- **Dataset (id z `docs/datasets.md`) i fingerprint danych:** `online_shoppers` (Online Shoppers Purchasing Intention, UCI id 468, CC BY 4.0, DOI `https://doi.org/10.24432/C5F88Q`), `data_fingerprint` (SHA-256 surowego CSV): `b3055ee355f59134d851d32641183cb4a8b45def7124d2f50442a042f358e0d9`.
- **Cechy wejściowe i przygotowanie danych:** 16 zatwierdzonych cech — 9 numerycznych (`Administrative`, `Administrative_Duration`, `Informational`, `Informational_Duration`, `ProductRelated`, `ProductRelated_Duration`, `BounceRates`, `ExitRates`, `SpecialDay`) oraz 7 kategorycznych (`Month`, `OperatingSystems`, `Browser`, `Region`, `TrafficType`, `VisitorType`, `Weekend`). Przed predykcją działa bezstanowa funkcja `normalize_input` (m.in. ujednolicenie `June` -> `Jun`), a na etapie treningu `filter_training_rows` usuwa `125` zduplikowanych wierszy.
- **Strategia splitu z kontraktu i liczebności zbiorów:** `stratified_random` (`test_size = 0.2`, `random_state = 42`); po usunięciu duplikatów: `n_train = 9764`, `n_test = 2441` (w zbiorze testowym: `382` klasy pozytywnej `true` i `2059` klasy negatywnej).

## Metryki

- **Metryka główna na zbiorze testowym (`F1`), w porównaniu z `DummyClassifier` i baseline `LogisticRegression`:**
  - `DummyClassifier` (`most_frequent`): `F1 = 0.0000` (`Accuracy = 0.8435`, `Precision = 0.0000`, `Recall = 0.0000`)
  - `LogisticRegression` (baseline): `F1 = 0.0728` (`Accuracy = 0.8435`, `Precision = 0.5000`, `Recall = 0.0393`)
  - `ag_fast` (model produkcyjny): `F1 = 0.4099` (`Accuracy = 0.7546`, `Precision = 0.3286`, `Recall = 0.5445`)
- **Pozostałe metryki i macierz pomyłek (`ag_fast`, `n_test = 2441`):**
  - Macierz pomyłek `ag_fast`: `TP = 208`, `FP = 425`, `FN = 174`, `TN = 1634` (dla porównania `DummyClassifier`: `TP = 0, FP = 0, FN = 382, TN = 2059`; `LogisticRegression`: `TP = 15, FP = 15, FN = 367, TN = 2044`).
  - Charakterystyka operacyjna pakietu (pomiar w odizolowanym procesie): czas ładowania `478.28 ms`, czas predykcji `49.72 ms` (dla `2441` wierszy), rozmiar pakietu `3.08 MB` (`3152.97 KB`), pamięć procesu RSS `178.82 MB`.

## Ograniczenia i ryzyka

- **Ograniczenia danych (z `docs/datasets.md`):**
  - Część cech (`BounceRates`, `ExitRates`) to metryki analityczne Google Analytics, których końcowy użytkownik nie zna ręcznie — realnym klientem API jest system analityczny, a formularz UI będzie pełnić rolę symulatora sesji.
  - Kolumny `OperatingSystems`, `Browser`, `Region` i `TrafficType` są zakodowane liczbami bez słownika w dokumentacji źródłowej (traktowane jako kategorie).
  - Cecha `PageValues` została wykluczona polityką kursu z powodu niejednoznacznej dostępności w momencie predykcji, co ogranicza maksymalny wynik `F1`.
- **Znane błędy i sytuacje, w których model zawodzi:**
  - Umiarkowany `Precision` (`0.3286`, `FP = 425`): model generuje fałszywe alarmy, co w praktyce oznacza częstsze proponowanie rabatu użytkownikom, którzy i tak nie kupią (lub kupią bez rabatu) — wymaga monitorowania kosztu kampanii rabatowych.
  - Model nie wykrywa ok. `45,5%` sesji zakupowych (`FN = 174`), szczególnie krótszych lub nietypowych sesji; ponadto dane pochodzą z jednego roku, więc zmiana zachowań klientów (sezonowość, nowe typy ruchu/przeglądarek) może powodować dryf i spadek jakości predykcji.

## Wersje

- **Wersje bibliotek modelu i git SHA treningu:**
  - `git_sha`: `d3841c09623f8ac1255930b65e68cf4ff138be5e`
  - Biblioteki (`metadata.json`): `python==3.11.17`, `autogluon.tabular==1.6.3`, `scikit-learn==1.7.2`, `pandas==2.3.3`, `numpy==2.2.6`, `joblib==1.6.0`, `wandb==0.30.0`.
