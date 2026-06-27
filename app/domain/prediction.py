from __future__ import annotations

import math
import statistics
from .models import MarketQuote, PredictionInterval, PriceHistory
from app.ml.features import prediction_factor_metrics


class T7Predictor:
    def predict(
        self,
        quote: MarketQuote,
        history: PriceHistory | None = None,
        market_history: PriceHistory | None = None,
    ) -> PredictionInterval:
        raise NotImplementedError


class BaselineT7Predictor(T7Predictor):
    """EWMA-like baseline used before the trained LightGBM model exists."""

    def __init__(self, horizon_days: int = 7, fallback_vol: float = 0.035):
        self.horizon_days = horizon_days
        self.fallback_vol = fallback_vol

    def predict(
        self,
        quote: MarketQuote,
        history: PriceHistory | None = None,
        market_history: PriceHistory | None = None,
    ) -> PredictionInterval:
        current = max(quote.sell_price, 0.01)
        prices = history.prices if history and history.prices else []
        prices = [price for price in prices if price and price > 0]

        if len(prices) < 8:
            spread_penalty = self._spread_penalty(quote)
            p50 = current * (1.0 - spread_penalty)
            band = self.fallback_vol * math.sqrt(self.horizon_days)
            metrics = prediction_factor_metrics(
                current_price=current,
                predicted_price=p50,
                history=history,
                market_history=market_history,
                horizon_days=self.horizon_days,
            )
            return PredictionInterval(
                p05=max(p50 * math.exp(-1.645 * band), 0.01),
                p50=p50,
                p95=p50 * math.exp(1.645 * band),
                confidence=0.35,
                model_name="baseline_fallback",
                **metrics,
            )

        returns = [
            math.log(prices[i] / prices[i - 1])
            for i in range(1, len(prices))
            if prices[i - 1] > 0 and prices[i] > 0
        ]
        recent = returns[-30:]
        drift = statistics.mean(recent) if recent else 0.0
        vol = statistics.pstdev(recent) if len(recent) >= 2 else self.fallback_vol
        vol = max(min(vol, 0.20), 0.005)

        p50 = current * math.exp(drift * self.horizon_days)
        band = vol * math.sqrt(self.horizon_days)
        confidence = min(0.85, 0.45 + len(recent) / 100)
        metrics = prediction_factor_metrics(
            current_price=current,
            predicted_price=p50,
            history=history,
            market_history=market_history,
            horizon_days=self.horizon_days,
        )
        return PredictionInterval(
            p05=max(p50 * math.exp(-1.645 * band), 0.01),
            p50=p50,
            p95=p50 * math.exp(1.645 * band),
            confidence=confidence,
            model_name="baseline_log_return",
            **metrics,
        )

    @staticmethod
    def _spread_penalty(quote: MarketQuote) -> float:
        if quote.buy_price is None or quote.buy_price <= 0:
            return 0.0
        spread = max(quote.sell_price - quote.buy_price, 0.0) / quote.sell_price
        return min(spread * 0.25, 0.03)
