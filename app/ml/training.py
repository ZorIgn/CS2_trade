from __future__ import annotations

from dataclasses import dataclass
import sqlite3

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

from app.ml.features import FEATURE_COLUMNS
from app.ml.lightgbm_predictor import save_lightgbm_bundle


@dataclass(frozen=True)
class TrainingSummary:
    rows: int
    symbols: int
    model_path: str


def train_t7_quantile_model(
    *,
    db_path: str,
    model_path: str,
    platform: str = "buff",
    horizon_days: int = 7,
    min_rows: int = 80,
) -> TrainingSummary:
    frame = build_training_frame(db_path, platform=platform, horizon_days=horizon_days)
    if len(frame) < min_rows:
        raise ValueError(f"Not enough training rows: {len(frame)} < {min_rows}")

    train = frame.sort_values("dt")
    x = train[FEATURE_COLUMNS]
    y = train["target"]

    params = {
        "n_estimators": 240,
        "learning_rate": 0.035,
        "num_leaves": 31,
        "min_child_samples": 10,
        "subsample": 0.9,
        "colsample_bytree": 0.9,
        "random_state": 42,
        "verbose": -1,
    }
    models = {
        "p05": LGBMRegressor(objective="quantile", alpha=0.05, **params),
        "p50": LGBMRegressor(objective="quantile", alpha=0.50, **params),
        "p95": LGBMRegressor(objective="quantile", alpha=0.95, **params),
    }
    for model in models.values():
        model.fit(x, y)

    confidence = min(0.85, 0.45 + len(frame) / 5000)
    save_lightgbm_bundle(model_path, models, confidence=confidence)
    return TrainingSummary(
        rows=len(frame),
        symbols=int(frame["market_hash_name"].nunique()),
        model_path=model_path,
    )


def build_training_frame(
    db_path: str,
    *,
    platform: str = "buff",
    horizon_days: int = 7,
) -> pd.DataFrame:
    with sqlite3.connect(db_path) as conn:
        raw = pd.read_sql_query(
            """
            SELECT market_hash_name, ts, sell_price, volume
            FROM price_history_daily
            WHERE platform = ?
            ORDER BY market_hash_name, ts
            """,
            conn,
            params=(platform,),
        )
    if raw.empty:
        return pd.DataFrame(columns=["market_hash_name", "dt", "target", *FEATURE_COLUMNS])

    unit = "ms" if raw["ts"].max() > 10_000_000_000 else "s"
    raw["dt"] = pd.to_datetime(raw["ts"], unit=unit, utc=True).dt.floor("D")
    raw["sell_price"] = raw["sell_price"].astype(float)
    daily = (
        raw.sort_values("dt")
        .groupby(["market_hash_name", "dt"], as_index=False)
        .agg(sell_price=("sell_price", "last"), volume=("volume", "sum"))
    )

    frames: list[pd.DataFrame] = []
    for _, group in daily.groupby("market_hash_name"):
        group = group.sort_values("dt").copy()
        group["log_price"] = np.log(group["sell_price"].clip(lower=0.01))
        for days in [1, 3, 7, 14]:
            group[f"ret_{days}"] = group["log_price"].diff(days)
        group["daily_ret"] = group["log_price"].diff()
        group["vol_7"] = group["daily_ret"].rolling(7).std()
        group["vol_14"] = group["daily_ret"].rolling(14).std()
        group["drawdown_30"] = group["log_price"] - group["log_price"].rolling(30).max()
        group["volume_7"] = group["volume"].rolling(7).sum()
        group["spread"] = 0.0
        group["sell_num"] = 0.0
        group["buy_num"] = 0.0
        group["depth"] = group["volume_7"].fillna(0)
        group["future_price"] = group["sell_price"].shift(-horizon_days)
        group["target"] = np.log(group["future_price"] / group["sell_price"])
        frames.append(group)

    frame = pd.concat(frames, ignore_index=True)
    columns = ["market_hash_name", "dt", "target", *FEATURE_COLUMNS]
    frame = frame[columns].replace([np.inf, -np.inf], np.nan).dropna()
    return frame

