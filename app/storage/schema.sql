CREATE TABLE IF NOT EXISTS skin_templates (
    id TEXT PRIMARY KEY,
    market_hash_base TEXT NOT NULL,
    collection TEXT NOT NULL,
    rarity TEXT NOT NULL,
    min_float DOUBLE PRECISION NOT NULL,
    max_float DOUBLE PRECISION NOT NULL,
    stattrak_eligible BOOLEAN NOT NULL DEFAULT TRUE,
    is_souvenir BOOLEAN NOT NULL DEFAULT FALSE,
    is_contraband BOOLEAN NOT NULL DEFAULT FALSE,
    special_kind TEXT NOT NULL DEFAULT 'none',
    source TEXT NOT NULL DEFAULT 'csqaq',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_skin_templates_collection_rarity
ON skin_templates(collection, rarity);

CREATE TABLE IF NOT EXISTS market_quotes (
    market_hash_name TEXT NOT NULL,
    platform TEXT NOT NULL,
    sell_price NUMERIC(18, 4) NOT NULL,
    sell_num INTEGER NOT NULL DEFAULT 0,
    buy_price NUMERIC(18, 4),
    buy_num INTEGER NOT NULL DEFAULT 0,
    turnover_7d INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'csqaq',
    observed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (market_hash_name, platform, observed_at)
);

CREATE INDEX IF NOT EXISTS idx_market_quotes_latest
ON market_quotes(platform, market_hash_name, observed_at DESC);

CREATE TABLE IF NOT EXISTS price_history_daily (
    market_hash_name TEXT NOT NULL,
    platform TEXT NOT NULL,
    ts TIMESTAMPTZ NOT NULL,
    sell_price NUMERIC(18, 4) NOT NULL,
    sell_num INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'csqaq',
    PRIMARY KEY (market_hash_name, platform, ts)
);

CREATE TABLE IF NOT EXISTS model_predictions (
    market_hash_name TEXT NOT NULL,
    platform TEXT NOT NULL,
    horizon_days INTEGER NOT NULL DEFAULT 7,
    p05 NUMERIC(18, 4) NOT NULL,
    p50 NUMERIC(18, 4) NOT NULL,
    p95 NUMERIC(18, 4) NOT NULL,
    confidence DOUBLE PRECISION NOT NULL,
    model_name TEXT NOT NULL,
    predicted_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (market_hash_name, platform, horizon_days, predicted_at)
);

CREATE TABLE IF NOT EXISTS recipe_evaluations (
    recipe_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    total_cost NUMERIC(18, 4) NOT NULL,
    static_ev NUMERIC(18, 4) NOT NULL,
    t7_ev NUMERIC(18, 4) NOT NULL,
    t7_roi DOUBLE PRECISION NOT NULL,
    p_loss DOUBLE PRECISION NOT NULL,
    var_95 NUMERIC(18, 4) NOT NULL,
    cvar_95 NUMERIC(18, 4) NOT NULL,
    score DOUBLE PRECISION NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (recipe_id, request_hash, created_at)
);

