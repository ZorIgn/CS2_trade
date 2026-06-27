from __future__ import annotations

from app.config import get_settings
from app.data.sample_catalog import sample_catalog, sample_quotes
from app.domain.ev import EvaluationEngine
from app.domain.prediction import BaselineT7Predictor
from app.domain.recommender import RecommendationEngine
from app.domain.tradeup_rules import TradeUpRulesEngine
from app.integrations.csqaq import CSQAQClient
from app.services.csqaq_sync import CSQAQSyncService
from app.storage.sqlite_store import SQLiteStore


class AppContainer:
    def __init__(self):
        settings = get_settings()
        self.settings = settings
        self.store = SQLiteStore(settings.sqlite_db_path)
        self.csqaq_client = CSQAQClient(
            api_token=settings.csqaq_api_token,
            base_url=settings.csqaq_base_url,
        )
        self.csqaq_sync = CSQAQSyncService(
            settings,
            client=self.csqaq_client,
            store=self.store,
        )
        self.reload_market_data()

    def reload_market_data(self) -> None:
        db_catalog = self.store.load_catalog()
        db_quotes = self.store.load_latest_quotes(self.settings.default_platform)
        self.catalog = db_catalog if db_catalog.skins else sample_catalog()
        self.quotes = db_quotes if db_quotes else sample_quotes(self.settings.default_platform)
        self.rules = TradeUpRulesEngine(self.catalog)
        self.predictor = self._build_predictor()
        self.evaluator = EvaluationEngine(
            rules=self.rules,
            predictor=self.predictor,
            platform_fee_bps=self.settings.platform_fee_bps,
            liquidity_discount_bps=self.settings.liquidity_discount_bps,
            history_provider=lambda name: self.store.load_history(
                name, self.settings.default_platform
            ),
            market_history_provider=lambda platform: self.store.load_market_index(platform),
        )
        self.recommender = RecommendationEngine(self.catalog, self.evaluator)

    def _build_predictor(self):
        baseline = BaselineT7Predictor()
        try:
            from app.ml.lightgbm_predictor import LightGBMT7Predictor

            return LightGBMT7Predictor(self.settings.t7_model_path, fallback=baseline)
        except Exception:
            return baseline


container = AppContainer()
