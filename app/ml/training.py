"""T+7 因子模型训练 — LightGBM P05/P50/P95 分位数回归

标签: y = log(price_t+7 / price_t)
特征: 价格/成交/大盘/Alpha/炼金/风险 六类共 38 因子
"""

from __future__ import annotations

from dataclasses import dataclass
import os
import sqlite3

os.environ.setdefault("LOKY_MAX_CPU_COUNT", "2")

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

from app.ml.features import FEATURE_COLUMNS, build_alchemy_metadata
from app.ml.lightgbm_predictor import save_lightgbm_bundle


@dataclass(frozen=True)
class TrainingSummary:
    rows: int
    symbols: int
    model_path: str
    raw_history_rows: int = 0
    raw_history_symbols: int = 0
    feature_rows: int = 0
    feature_symbols: int = 0
    dropped_rows: int = 0
    train_start: str = ""
    train_end: str = ""


def train_t7_quantile_model(
    *,
    db_path: str,
    model_path: str,
    platform: str = "buff",
    horizon_days: int = 7,
    min_rows: int = 80,
) -> TrainingSummary:
    raw_stats = _load_raw_history_stats(db_path, platform)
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
    feature_symbols = int(frame["market_hash_name"].nunique())
    train_start = str(frame["dt"].min()) if "dt" in frame.columns and not frame.empty else ""
    train_end = str(frame["dt"].max()) if "dt" in frame.columns and not frame.empty else ""
    metadata = {
        "platform": platform,
        "horizon_days": horizon_days,
        "raw_history_rows": raw_stats["rows"],
        "raw_history_symbols": raw_stats["symbols"],
        "feature_rows": int(len(frame)),
        "feature_symbols": feature_symbols,
        "dropped_rows": max(raw_stats["rows"] - int(len(frame)), 0),
        "train_start": train_start,
        "train_end": train_end,
        "training_data_scope": "all rows in price_history_daily for the selected platform; no LIMIT or sampling before feature construction",
    }
    save_lightgbm_bundle(model_path, models, confidence=confidence, metadata=metadata)
    return TrainingSummary(
        rows=int(len(frame)),
        symbols=feature_symbols,
        model_path=model_path,
        raw_history_rows=raw_stats["rows"],
        raw_history_symbols=raw_stats["symbols"],
        feature_rows=int(len(frame)),
        feature_symbols=feature_symbols,
        dropped_rows=max(raw_stats["rows"] - int(len(frame)), 0),
        train_start=train_start,
        train_end=train_end,
    )


def build_training_frame(
    db_path: str,
    *,
    platform: str = "buff",
    horizon_days: int = 7,
) -> pd.DataFrame:
    """构建完整训练特征矩阵，包含所有六类因子"""
    with sqlite3.connect(db_path) as conn:
        raw = pd.read_sql_query(
            """SELECT market_hash_name, ts, sell_price, volume
               FROM price_history_daily WHERE platform = ?
               ORDER BY market_hash_name, ts""",
            conn, params=(platform,),
        )
        symbol_meta = _load_symbol_metadata(conn)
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

    # ── 大盘指数 ──
    mkt_all = (daily.assign(log_price=lambda f: np.log(f["sell_price"].clip(lower=0.01)))
               .groupby("dt", as_index=False)
               .agg(market_log_price=("log_price", "mean"), market_volume=("volume", "sum"))
               .sort_values("dt"))

    mkt_all["market_daily_ret"] = mkt_all["market_log_price"].diff()
    for d, lo, hi in [(7, -0.35, 0.35), (14, -0.55, 0.55), (30, -0.55, 0.55)]:
        mkt_all[f"market_ret_{d}"] = mkt_all["market_log_price"].diff(d).clip(lo, hi)
    for d in [7, 14]:
        mkt_all[f"market_vol_{d}"] = mkt_all["market_daily_ret"].rolling(d).std().clip(0.002, 0.25 if d == 7 else 0.20)
    mkt_all["market_index_drawdown"] = (mkt_all["market_log_price"] -
                                         mkt_all["market_log_price"].rolling(30).max()).clip(-0.5, 0.1)

    mkt_cols = [c for c in mkt_all.columns if c.startswith("market_") and c != "market_daily_ret"]
    mkt_cols.append("dt")

    # ── 炼金元数据 ──
    alchemy_meta = build_alchemy_metadata(db_path)

    # ── 逐饰品构建特征 ──
    frames: list[pd.DataFrame] = []
    for _, group in daily.groupby("market_hash_name"):
        group = group.sort_values("dt").copy()
        n_rows = len(group)
        market_hash_name = group["market_hash_name"].iloc[0]
        base_name = _base_name(market_hash_name)
        meta_row = _metadata_for_symbol(market_hash_name, symbol_meta)
        collection = meta_row.get("collection", "")
        rarity = meta_row.get("rarity", "")
        special_kind = meta_row.get("special_kind", "none")

        # 价格因子
        group["log_price"] = np.log(group["sell_price"].clip(lower=0.01))
        for days in [1, 3, 7, 14, 30]:
            group[f"ret_{days}"] = group["log_price"].diff(days)
        group["daily_ret"] = group["log_price"].diff()
        group["price_percentile"] = (group["log_price"].rolling(30, min_periods=5)
                                     .rank(pct=True).fillna(0.5))

        # 风险因子
        for days in [7, 14, 30]:
            group[f"vol_{days}"] = group["daily_ret"].rolling(days).std().fillna(0.02).clip(0, 0.5)
        group["drawdown_30"] = group["log_price"] - group["log_price"].rolling(30, min_periods=1).max()

        # 成交因子
        group["volume_24h"] = group["volume"].fillna(0)
        group["volume_7d"] = group["volume"].rolling(7, min_periods=1).sum()
        group["volume_change_7d"] = ((group["volume_7d"] - group["volume_7d"].shift(7)) /
                                     group["volume_7d"].shift(7).clip(lower=1)).fillna(0).clip(-5, 5)
        group["sell_num"] = 0.0
        group["buy_num"] = 0.0
        group["depth"] = group["volume_7d"].fillna(0)
        group["spread"] = 0.0

        # 流动性风险
        group["liquidity_risk_score"] = 1.0 / np.log(group["depth"].clip(lower=0) + 2)
        group["price_gap_risk"] = group["spread"] * group["vol_14"].fillna(0.02)

        # ── 炼金因子 (全局常量) ──
        group["is_popular_material"] = (1.0 if base_name in alchemy_meta.get("popular_materials", set()) else 0.0)
        group["is_popular_output"]   = (1.0 if base_name in alchemy_meta.get("popular_outputs", set())   else 0.0)
        group["is_low_float"]        = 0.0
        group["near_float_boundary"] = 0.0
        group["is_stattrak"]         = (1.0 if "StatTrak" in base_name or "StatTrak" in market_hash_name else 0.0)
        group["is_rare_collection"]  = 1.0 if collection in alchemy_meta.get("rare_collections", set()) else 0.0
        group["recipe_usage_count"]  = float(
            alchemy_meta.get("recipe_usage", {}).get(base_name, 0)
            or alchemy_meta.get("recipe_collection_usage", {}).get(_norm_collection(collection), 0)
        )
        group["collection"] = collection
        group["rarity"] = rarity
        group["special_kind"] = special_kind
        group["is_souvenir"] = 1.0 if market_hash_name.startswith("Souvenir ") else 0.0

        # ── 合并大盘 ──
        group = group.merge(mkt_all[mkt_cols], on="dt", how="left")
        for c in mkt_cols:
            if c != "dt" and c not in group.columns:
                group[c] = 0.0
            elif c != "dt":
                group[c] = group[c].fillna(0.0)

        # Alpha
        group["alpha_7"]  = group["ret_7"]  - group["market_ret_7"]
        group["alpha_14"] = group["ret_14"] - group["market_ret_14"]
        group["alpha_30"] = group["ret_30"] - group["market_ret_30"]
        group["relative_strength_7"]  = group["alpha_7"]  / group["market_vol_7"].clip(lower=0.005)
        group["relative_strength_14"] = group["alpha_14"] / group["market_vol_14"].clip(lower=0.005)

        # 目标
        group["future_price"] = group["sell_price"].shift(-horizon_days)
        group["target"] = np.log(group["future_price"] / group["sell_price"].clip(lower=0.01))
        frames.append(group)

    frame = pd.concat(frames, ignore_index=True)
    for col in FEATURE_COLUMNS:
        if col not in frame.columns:
            frame[col] = 0.0
    metadata_columns = ["collection", "rarity", "special_kind", "is_souvenir"]
    columns = ["market_hash_name", "dt", "target"] + FEATURE_COLUMNS + metadata_columns
    frame = frame[columns].replace([np.inf, -np.inf], np.nan)
    frame = frame.dropna(subset=["target"])
    for col in FEATURE_COLUMNS:
        frame[col] = frame[col].fillna(0.0)
    return frame


def _base_name(market_hash_name: str) -> str:
    import re
    s = re.sub(r"^StatTrak™\s+", "", market_hash_name)
    s = re.sub(r"^Souvenir\s+", "", s)
    s = re.sub(r"\s+\(.*\)$", "", s)
    return s


def _load_raw_history_stats(db_path: str, platform: str) -> dict[str, int]:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS rows, COUNT(DISTINCT market_hash_name) AS symbols
            FROM price_history_daily
            WHERE platform = ?
            """,
            (platform,),
        ).fetchone()
    return {
        "rows": int(row[0] or 0),
        "symbols": int(row[1] or 0),
    }


def _load_symbol_metadata(conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
    meta: dict[str, dict[str, str]] = {}
    try:
        rows = conn.execute(
            """
            SELECT market_hash_name, market_hash_base, collection, rarity, special_kind
            FROM market_goods
            """
        ).fetchall()
        for market_hash_name, base, collection, rarity, special_kind in rows:
            row = {
                "collection": collection or "",
                "rarity": rarity or "",
                "special_kind": special_kind or "none",
            }
            if market_hash_name:
                meta[str(market_hash_name)] = row
            if base:
                meta.setdefault(str(base), row)
    except Exception:
        pass
    try:
        rows = conn.execute(
            """
            SELECT market_hash_base, collection, rarity, special_kind
            FROM skin_templates
            """
        ).fetchall()
        for base, collection, rarity, special_kind in rows:
            if base:
                meta.setdefault(
                    str(base),
                    {
                        "collection": collection or "",
                        "rarity": rarity or "",
                        "special_kind": special_kind or "none",
                    },
                )
    except Exception:
        pass
    return meta


def _metadata_for_symbol(market_hash_name: str, meta: dict[str, dict[str, str]]) -> dict[str, str]:
    return meta.get(market_hash_name) or meta.get(_base_name(market_hash_name)) or {}


def _norm_collection(value: str | None) -> str:
    import re
    text = (value or "").lower()
    return re.sub(r"[\s_\-:：·（）()\[\]]+", "", text)
