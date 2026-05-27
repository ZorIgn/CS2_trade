# CS Trade

CS Trade is a backend-first MVP for a CS2 trade-up recommendation platform.

The primary workflow is recommendation:

1. User submits budget, target rarity, platform, risk level, liquidity floor, and T+7 holding horizon.
2. The engine generates candidate recipes.
3. The trade-up rules engine calculates outcomes, probabilities, and output floats using the post-October-2025 normalized float formula.
4. Market data and a T+7 predictor produce dynamic EV.
5. Risk metrics filter and rank recipes.

The secondary workflow is recipe evaluation: a user submits an existing 10-item or 5-Covert recipe and receives EV/risk diagnostics.

## Current MVP

- Pure Python trade-up rules engine.
- Regular 10-item contracts and 5-Covert special contracts.
- Normalized input float formula.
- Collection-weighted outcome probability.
- Static EV, T+7 EV, loss probability, VaR/CVaR, liquidity risk, and float-edge risk.
- CSQAQ API client for real endpoints.
- FastAPI endpoints for recommendation and recipe evaluation.
- Sample in-memory catalog so the service can run without an API token.

## Run

```bash
python -m uvicorn app.main:app --reload
```

Open:

```text
http://127.0.0.1:8000/
```

API docs:

```text
http://127.0.0.1:8000/docs
```

The web desk includes:

- 配方搜索：budget/risk/platform/liquidity filters with ranked recommendations.
- 推荐详情：materials, outcome probabilities, output floats, T+7 prediction, EV and risk.
- 炉子评估：manual 10-item recipe evaluation.
- 数据同步：per-user CSQAQ API key + whitelist IP test, container sync, history sync.
- 系统状态：local cache and predictor summary.

## CSQAQ data

Set `CSQAQ_API_TOKEN` and bind your IP in CSQAQ before calling real endpoints.
For multi-user use, the API also accepts a per-request `api_key` and
`whitelist_ip`, so users can submit their own CSQAQ credentials without storing
them on the server.

For local single-user development, create an ignored `.env.local`:

```text
CSQAQ_API_TOKEN=your_token
CSQAQ_WHITELIST_IP=your_bound_ip
```

Important endpoints used by the client:

- `POST /goods/getPriceByMarketHashName`
- `POST /info/chart`
- `POST /goods/get_goods_template`
- `POST /info/container_data_info`
- `GET /info/good/container_detail`
- `POST /info/get_good_id`

Sync a small real container sample:

```bash
set CSQAQ_API_TOKEN=your_token
python -B scripts/sync_csqaq.py container 1 --detail-limit 80 --platform buff
python -B scripts/sync_csqaq.py histories --limit 80 --period 90 --platform buff
```

Or provide credentials at runtime:

```bash
python -B scripts/sync_csqaq.py --ask-api-key --whitelist-ip 218.205.232.176 container 1 --detail-limit 80 --platform buff
```

If CSQAQ reports an IP mismatch, update the account whitelist to the IP in the
error message, or explicitly run:

```bash
python -B scripts/sync_csqaq.py bind-ip
```

The HTTP API equivalents are:

- `POST /api/csqaq/credentials/test`
- `POST /api/csqaq/sync/container`
- `POST /api/csqaq/sync/containers`
- `POST /api/csqaq/sync/histories`

Each endpoint accepts:

```json
{
  "credentials": {
    "api_key": "your_csqaq_token",
    "whitelist_ip": "218.205.232.176"
  }
}
```

Train the T+7 LightGBM quantile model after history rows exist:

```bash
python -B scripts/train_t7_model.py --platform buff --min-rows 80
```

## Next implementation steps

1. Persist CSQAQ template/price/chart data into PostgreSQL.
2. Build a catalog normalizer that derives paint-level float caps from CSQAQ exterior rows.
3. Replace sample quotes with live CSQAQ quotes.
4. Train a LightGBM quantile model for T+7 P05/P50/P95 prediction.
5. Add frontend pages for recommendation search, recipe detail, custom evaluation, backtests, and market monitor.
