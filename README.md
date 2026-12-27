# Vayu Pramaan

**Delhi air-quality forecasts you can verify.** Every forecast is hashed into a public ledger before the day it predicts, then graded in the open against CPCB's official AQI, simple baselines and Copernicus CAMS.

[![Live console](https://img.shields.io/badge/live%20console-vayu--pramaan.vercel.app-e5484d?style=flat-square)](https://vayu-pramaan.vercel.app)
[![CI](https://github.com/lakshaysharmaug22-crypto/vayu-pramaan/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/lakshaysharmaug22-crypto/vayu-pramaan/actions/workflows/ci.yml)
[![Daily forecast](https://github.com/lakshaysharmaug22-crypto/vayu-pramaan/actions/workflows/daily.yml/badge.svg?branch=main)](https://github.com/lakshaysharmaug22-crypto/vayu-pramaan/actions/workflows/daily.yml)
[![Nomad QA](https://github.com/lakshaysharmaug22-crypto/vayu-pramaan/actions/workflows/nomad-qa.yml/badge.svg?branch=main)](https://github.com/lakshaysharmaug22-crypto/vayu-pramaan/actions/workflows/nomad-qa.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-111111?style=flat-square)](LICENSE)
![Python](https://img.shields.io/badge/python-3.11-111111?style=flat-square)

**[Live console](https://vayu-pramaan.vercel.app)** · [Public API](https://vayu-pramaan.vercel.app/api/v1/catalog.json) · [OpenAPI spec](https://vayu-pramaan.vercel.app/api/v1/openapi.json) · [QA report on Nomad Loop Engine](https://nomad-loop-engine.vercel.app/target)

![Vayu Pramaan demo: 2024 burning season playback on the 3D map, then the forecast, what-if and search views](docs/demo.gif)

## Results

Walk-forward backtest over eight October–November smog seasons (2019–2026, 488 forecast days per lead). The model is retrained before each season and never sees the season it is scored on. Runs are deterministic: the same data gives the same numbers.

| Lead | MAE (AQI) | Persistence | Skill vs persistence | Diebold-Mariano p | 80% band coverage |
|---|---|---|---|---|---|
| 1 day | **31.2** | 35.5 | 12.0% | <0.001 | 79% |
| 2 days | **42.7** | 50.8 | 15.9% | <0.001 | 75% |
| 3 days | **47.2** | 57.7 | 18.2% | <0.001 | 78% |
| 4 days | **49.1** | 62.4 | 21.2% | <0.001 | 78% |

The live forecast for the next three days is 2, 3 and 4 days from the last observed day.

- **Severe days (AQI > 400):** two days ahead, a 15% risk threshold flags 59 of 67 severe days with 106 false alarms. The median forecast itself rarely goes above 400, so read P(severe), not the headline number.
- **Ground truth:** the AQI read from CPCB's 2026 bulletins matched two independent transcriptions on every shared day (309 and 348 days).
- **Data:** 671,000 satellite fire detections, 2.34M hourly readings from 37 CPCB stations, and 3,610 city-AQI days (from Jan 2017).
- **Pipeline:** 3.2M raw rows checked against 24 data checks in about two minutes a run, every day on GitHub Actions.
- **Integrity:** SHA-256 Merkle roots in a hash chain. The chain is verified in CI and in the visitor's browser, and anchored with OpenTimestamps.

## How it works

```mermaid
flowchart LR
    subgraph Sources["Open data, no API keys"]
        F[NASA FIRMS<br/>VIIRS fires]
        O[CPCB daily bulletin<br/>official Delhi AQI]
        S[CPCB stations<br/>OpenCity + OpenAQ]
        W[Open-Meteo<br/>weather + mixing height]
        K[Copernicus CAMS<br/>via Open-Meteo]
    end
    subgraph Actions["GitHub Actions · daily 06:00 IST"]
        P[Python pipeline<br/>8 stages]
        D[(DuckDB<br/>warehouse)]
        M[Ridge + LightGBM<br/>+ conformal bands]
        L[Hash-chained<br/>ledger]
    end
    subgraph Web["Vercel · static"]
        C[Live console<br/>MapLibre + deck.gl]
        A[JSON API v1<br/>+ OpenAPI 3.1]
    end
    N[Nomad Loop Engine<br/>autonomous QA]
    O & F & S & W & K --> P --> D --> M --> L
    L --> C & A
    C -- every deploy --> N
    N -- report + release gate --> C
```

### Pipeline flow

```mermaid
flowchart TB
    I[1 · Ingest<br/>official AQI · fires · stations · weather · CAMS] --> V[2 · Validate<br/>contracts · freshness]
    V --> T[3 · Transform<br/>CPCB AQI method · state split · wind corridor]
    T --> Fe[4 · Features<br/>only what is known at issue time]
    Fe --> Mo[5 · Model<br/>walk-forward backtest · live forecast]
    Mo --> Le[6 · Ledger<br/>commit future targets · verify · grade]
    Le --> In[7 · Insights<br/>findings · GRAP desk · drift · what-if]
    In --> Ex[8 · Export<br/>site JSON · API · lineage]
    V -. contract fails .-> H[Halt run,<br/>keep last good site]
    Mo -. step fails .-> H
```

Every step writes rows in/out, checks, freshness and timing to `data/runs/run_*.json`. The console's Pipeline and Lineage views are drawn from those manifests.

## What's in the console

| Section | Skill shown | What it does |
|---|---|---|
| 3D map | Geospatial viz | Fire columns, wind and smoke paths, station pillars and an AQI surface, with season playback and a fly-through camera |
| Next 3 days | Data science | p10/p50/p90 forecasts, backtest against baselines, calibration, SHAP drivers |
| What-if | Data science | Re-forecast with more or fewer fires, a different wind or mixing height |
| Model arena | ML evaluation | The blend vs LightGBM alone, ridge alone, persistence and climatology, with CAMS as a reference |
| Smog findings | Data analysis | Six SQL studies: smoke travel time, wind corridor, local floor, state split, Diwali, CAMS misses |
| GRAP decision desk | Business analysis | Turns P(severe) into a GRAP call; cost sliders set the warning threshold; stakeholder memo |
| Ask Vayu | AI analytics | Text-to-SQL agent on read-only views with guardrails and a 25-question eval set |
| Pipeline, Lineage, Health | Data engineering | Run manifests, DAG with live counts, seasonal PSI drift monitor |
| Open data | Data engineering | Static JSON API v1, OpenAPI 3.1 spec, dataset catalog |
| Public ledger | Systems | Verify any block in the browser with the Web Crypto API |
| Tested by Nomad Loop | QA engineering | Latest autonomous QA scan of this site |

Press `/` anywhere in the console to search dates, stations, findings and endpoints.

## Design decisions

- **One source of truth.** From 2026 the city AQI is the figure CPCB publishes, not a re-computation. A bulletin row counts only if its date matches and the number agrees with the printed category. Earlier years are rebuilt from station data over the same 24 hours to 4 PM.
- **Unknown is not zero.** Days with no satellite file are null, never zero fires. Fire data for 2025 and November 2026 is missing, and the model is told so.
- **Average, don't tune.** Ridge and LightGBM are averaged with equal weights, so nothing is fitted to the seasons being scored.
- **Honest lead time.** Lead is counted from the last observed day, and `ledger.commit` rejects any row whose target date is not in the future.
- **Beat the dumb baseline first.** Every metric is reported against persistence and climatology, with a Diebold-Mariano test, before anything else.
- **Calibrated uncertainty.** Quantile models plus split-conformal widening, so the 80% band is a checked claim, not decoration.
- **Static by design.** The site is plain files on a CDN. There is no server to keep alive, and the API is versioned JSON.
- **Release gate.** [Nomad Loop Engine](https://github.com/lakshaysharmaug22-crypto/nomad-loop-engine) explores the production site after each deploy and fails the check on a confirmed major bug. Both projects show the same report.

## Run it locally

```bash
git clone https://github.com/lakshaysharmaug22-crypto/vayu-pramaan && cd vayu-pramaan
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m vp run --synthetic --mode history --no-llm   # offline, generated data, about 2 min
python -m vp verify                                    # check the public ledger
python -m http.server -d site 8000                     # open http://localhost:8000
```

Real data: `python scripts/fetch_opencity.py && python -m vp run --mode history`. Synthetic runs write to `data/synthetic/` and never touch real data or the ledger.

Optional secrets: `GROQ_API_KEY` or `GEMINI_API_KEY` (AI brief and agent), `FIRMS_MAP_KEY` (fire-data fallback).

## Tests and CI

- `tests/`: ledger tamper detection and Merkle proofs, SQL guard, CPCB breakpoints, PSI, station-file and bulletin parsers, source outages, missing fire days.
- **ci.yml:** unit tests, then the full pipeline on synthetic data, then ledger verification, on every push.
- **daily.yml:** forecast, commit, verify, timestamp and publish.
- **nomad-qa.yml:** QA scan after every production deploy.

## Project structure

```
vp/            pipeline: ingest, warehouse, features, model, ledger, insights, agent, export
site/          static console (vanilla JS, MapLibre GL, deck.gl) and JSON API
ledger/        append-only forecast ledger (JSONL entries + hash chain + .ots proofs)
data/runs/     run manifests
scripts/       station-file fetcher, Nomad report adapter
tests/         unit tests
```

## Roadmap

- **Severe-day recall:** a separate classifier for AQI > 400 did not beat P(severe) from the forecast, so the next step is better inputs, not another model.
- **Missing fire seasons:** 2025 and November 2026, from the FIRMS archive (needs a free map key).
- **Weather forecasts as inputs:** the model only sees weather up to the issue day.

## Data sources

NASA FIRMS VIIRS active fires · CPCB daily AQI bulletin · CPCB continuous monitoring stations (via OpenCity and the OpenAQ archive) · Open-Meteo historical and forecast weather · Copernicus Atmosphere Monitoring Service via Open-Meteo · Natural Earth boundaries. Each source's attribution terms apply.

## Author

**Lakshay Sharma** · [GitHub](https://github.com/lakshaysharmaug22-crypto)

Released under the [MIT License](LICENSE).
