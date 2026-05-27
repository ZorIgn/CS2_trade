from __future__ import annotations

import math
import statistics

from app.domain.models import MarketQuote, PriceHistory

FEATURE_COLUMNS = [
    "log_price",
    "ret_1",
    "ret_3",
    "ret_7",
    "ret_14",
    "vol_7",
    "vol_14",
    "drawdown_30",
    "volume_7",
    "spread",
    "sell_num",
    "buy_num",
    "depth",
]


def history_to_feature_row(quote: MarketQuote, history: PriceHistory | None) -> dict[str, float]:
    prices = [float(price) for price in (history.prices if history else []) if price and price > 0]
    volumes = [int(value or 0) for value in (history.volumes if history else [])]
    current = max(float(quote.sell_price), 0.01)
    if not prices:
        prices = [current]

    def ret(days: int) -> float:
        if len(prices) <= days:
            return 0.0
        return math.log(prices[-1] / prices[-1 - days])

    returns = [
        math.log(prices[i] / prices[i - 1])
        for i in range(1, len(prices))
        if prices[i - 1] > 0 and prices[i] > 0
    ]

    def vol(days: int) -> float:
        sample = returns[-days:]
        if len(sample) < 2:
            return 0.0
        return statistics.pstdev(sample)

    recent_30 = prices[-30:]
    peak = max(recent_30) if recent_30 else current
    drawdown = math.log(prices[-1] / peak) if peak > 0 else 0.0
    buy_price = quote.buy_price or quote.sell_price
    spread = max(quote.sell_price - buy_price, 0.0) / quote.sell_price if quote.sell_price else 0.0
    volume_7 = sum(volumes[-7:]) if volumes else quote.turnover_7d

    return {
        "log_price": math.log(current),
        "ret_1": ret(1),
        "ret_3": ret(3),
        "ret_7": ret(7),
        "ret_14": ret(14),
        "vol_7": vol(7),
        "vol_14": vol(14),
        "drawdown_30": drawdown,
        "volume_7": float(volume_7),
        "spread": spread,
        "sell_num": float(quote.sell_num),
        "buy_num": float(quote.buy_num),
        "depth": float(quote.sell_num + quote.buy_num + quote.turnover_7d),
    }

