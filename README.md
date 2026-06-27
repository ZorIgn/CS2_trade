# CS2 Trade Lab

CS2 Trade Lab is a FastAPI web application for evaluating Counter-Strike 2 trade-up contracts with market quotes, float-aware outcome probabilities, T+7 price forecasts, and risk metrics.

The project focuses on one practical workflow: build a candidate recipe, fetch live CSQAQ/Buff-style quotes, enumerate eligible outputs, and decide whether the expected value is worth the float, liquidity, and model risk.

## Highlights

- Trade-up rules engine for regular 10-item contracts and the newer 5-Covert special contract.
- Float normalization formula for every output: `output_min + average_normalized_input_float * output_float_range`.
- Collection-weighted output probabilities, including mixed-collection recipes.
- CSQAQ integration for catalog templates, market quotes, historical prices, containers, and good IDs.
- T+7 prediction pipeline with baseline and optional LightGBM quantile models.
- Risk report with EV, ROI, win/loss probability, VaR/CVaR, liquidity discount, float-boundary risk, Sharpe/Sortino, and factor decomposition.
- Browser UI for manual recipe evaluation and model/backtest report inspection.

## Current Trade-Up Rules

Rules implemented as of 2026-06-27:

- Regular contract: 10 inputs of the same rarity produce one item from the next rarity tier.
- Special Covert contract: 5 Covert inputs produce one special item from one of the submitted collections.
- 5 regular Covert inputs can output a regular knife or regular gloves item.
- 5 StatTrak Covert inputs can output a StatTrak knife; StatTrak and non-StatTrak inputs cannot be mixed.
- Souvenir weapon skins can be selected alongside normal skins. Souvenir attributes are removed and the result is a normal item.
- Contraband, stickers, capsules, agents, charms, music kits, patches, keys, passes, knives, and gloves are not valid normal inputs.

Official update references:

- [Counter-Strike 2 Update, 2025-10-22](https://steamstore-a.akamaihd.net/news/externalpost/steam_community_announcements/1814309641424632): Valve extended Trade Up Contract support to 5 Covert inputs.
- [Counter-Strike 2 Update, 2026-05-22](https://steamstore-a.akamaihd.net/news/externalpost/steam_community_announcements/1833334318570409): Valve allowed Souvenir quality items in Trade Up Contracts and clarified that Souvenir attributes are removed from the result.

## Reference Project Review

I reviewed and locally deployed [ZorIgn/csgo_trade_up_contract_calculator](https://github.com/ZorIgn/csgo_trade_up_contract_calculator). It is a single-script offline calculator built around static item files and a `price.zip` snapshot.

Useful ideas carried forward here:

- Explicit collection and rarity indexing for output enumeration.
- Per-output float recalculation from averaged normalized input floats.
- EV computation over all possible outputs, after platform fee assumptions.
- Practical liquidity filtering before treating a recipe as tradable.

Not copied directly:

- The old script uses 2019-era data and hard-coded local paths.
- It brute-forces recipe pairs in a long-running process instead of exposing a service API.
- It predates CS2's 2025 Covert special contract and 2026 Souvenir rule changes.

## Quick Start

Use Python 3.11+.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# Optional ML/backtest dependencies
pip install -r requirements-ml.txt

copy .env.example .env.local
python -m uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000.

A minimal `.env.local` looks like this:

```text
CSQAQ_API_TOKEN=your_token
DEFAULT_PLATFORM=buff
SQLITE_DB_PATH=app/storage/cs_trade.db
T7_MODEL_PATH=models/t7_lightgbm.pkl
```

## Data Pipeline

```bash
# Reset local generated market/model data
python scripts/reset_tradeup_data.py --yes

# Collect trade-up-related catalog and market data
python scripts/collect_full.py --reset --period 730 --max 0 --platform buff

# Train, backtest, and produce reports
python scripts/pipeline.py --skip-collect
```

Generated databases, model artifacts, reports, and charts are intentionally ignored by Git. Keep reproducible code in the repo; regenerate data locally with the scripts above.

## API Surface

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Service health check. |
| `GET /api/catalog` | Loaded skin templates and quote keys. |
| `POST /api/recipes/evaluate` | Evaluate an explicit recipe with supplied prices/quotes. |
| `POST /api/live/evaluate` | Frontend-oriented evaluation with live output fetching. |
| `POST /api/live/prices` | Fetch and normalize live quotes for market hash names. |
| `POST /api/market/items/search` | Search eligible recipe materials. |
| `POST /api/market/opportunities` | Scan market candidates under budget/risk constraints. |
| `GET /api/model/report` | Backtest and model report summary. |
| `GET /api/algorithm/metrics` | System capability and data status. |

## Project Layout

```text
app/
  domain/          Trade-up rules, EV, recommender, prediction, backtest logic
  integrations/    CSQAQ client and response normalizers
  storage/         SQLite persistence layer and schema
  ml/              Feature engineering and LightGBM training
  services/        Bootstrap and sync orchestration
  web/             Static browser UI
scripts/           Data sync, reset, training, pipeline, diagnostics
 tests/            Rule engine, normalizer, EV/recommender tests
```

## Development

```bash
python -m pytest
python -m py_compile app/domain/tradeup_rules.py app/domain/models.py app/integrations/csqaq_normalizer.py
```

The current test suite covers:

- Regular 10-item float formula and probability normalization.
- 5-Covert special contracts.
- Souvenir inputs and normal-result behavior.
- StatTrak Covert contracts excluding glove outputs.
- CSQAQ quote/template normalization, including Chinese knife/glove special kinds.

## Notes

This is an analytics tool, not financial advice. CS2 item markets are illiquid, fee-sensitive, and affected by game updates. Always verify live quotes, buy-order depth, float availability, and the latest Valve rules before executing a real trade-up.