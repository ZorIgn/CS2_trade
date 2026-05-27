from __future__ import annotations

from app.config import get_settings
from app.data.sample_catalog import sample_catalog, sample_quotes
from app.domain.ev import EvaluationEngine
from app.domain.prediction import BaselineT7Predictor
from app.domain.recommender import RecommendationEngine
from app.domain.tradeup_rules import TradeUpRulesEngine


class AppContainer:
    def __init__(self):
        settings = get_settings()
        self.settings = settings
        self.catalog = sample_catalog()
        self.quotes = sample_quotes(settings.default_platform)
        self.rules = TradeUpRulesEngine(self.catalog)
        self.predictor = BaselineT7Predictor()
        self.evaluator = EvaluationEngine(
            rules=self.rules,
            predictor=self.predictor,
            platform_fee_bps=settings.platform_fee_bps,
            liquidity_discount_bps=settings.liquidity_discount_bps,
        )
        self.recommender = RecommendationEngine(self.catalog, self.evaluator)


container = AppContainer()

