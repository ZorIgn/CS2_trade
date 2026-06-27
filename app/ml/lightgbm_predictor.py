from __future__ import annotations

from pathlib import Path
import math
import os
import pickle

os.environ.setdefault("LOKY_MAX_CPU_COUNT", "2")

import pandas as pd

from app.domain.models import MarketQuote, PredictionInterval, PriceHistory
from app.domain.prediction import BaselineT7Predictor, T7Predictor
from app.ml.features import FEATURE_COLUMNS, history_to_feature_row, prediction_factor_metrics


class LightGBMT7Predictor(T7Predictor):
    def __init__(self, model_path: str, fallback: T7Predictor | None = None):
        self.model_path = Path(model_path)
        self.fallback = fallback or BaselineT7Predictor()
        self.bundle = self._load_bundle()

    def predict(
        self,
        quote: MarketQuote,
        history: PriceHistory | None = None,
        market_history: PriceHistory | None = None,
    ) -> PredictionInterval:
        if self.bundle is None:
            return self.fallback.predict(quote, history, market_history)

        row = history_to_feature_row(quote, history, market_history)
        feature_columns = self.bundle["feature_columns"]
        x = pd.DataFrame([[row[column] for column in feature_columns]], columns=feature_columns)
        models = self.bundle["models"]
        try:
            r05 = float(models["p05"].predict(x)[0])
            r50 = float(models["p50"].predict(x)[0])
            r95 = float(models["p95"].predict(x)[0])
        except Exception:
            return self.fallback.predict(quote, history, market_history)

        low, mid, high = sorted([r05, r50, r95])
        current = max(quote.sell_price, 0.01)
        p50 = max(current * math.exp(mid), 0.01)
        metrics = prediction_factor_metrics(
            current_price=current,
            predicted_price=p50,
            history=history,
            market_history=market_history,
        )
        return PredictionInterval(
            p05=max(current * math.exp(low), 0.01),
            p50=p50,
            p95=max(current * math.exp(high), 0.01),
            confidence=float(self.bundle.get("confidence", 0.65)),
            model_name=str(self.bundle.get("model_name", "lightgbm_quantile")),
            **metrics,
        )

    def _load_bundle(self) -> dict | None:
        if not self.model_path.exists():
            return None
        with self.model_path.open("rb") as file:
            bundle = pickle.load(file)
        if not all(key in bundle for key in ["models", "feature_columns"]):
            return None
        return bundle


def save_lightgbm_bundle(
    model_path: str,
    models: dict,
    confidence: float = 0.65,
    metadata: dict | None = None,
) -> None:
    path = Path(model_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    bundle = {
        "model_name": "lightgbm_quantile",
        "feature_columns": FEATURE_COLUMNS,
        "models": models,
        "confidence": confidence,
        "metadata": metadata or {},
    }
    with path.open("wb") as file:
        pickle.dump(bundle, file)
