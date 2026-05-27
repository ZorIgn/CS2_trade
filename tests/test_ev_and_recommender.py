from app.data.sample_catalog import sample_catalog, sample_quotes
from app.domain.enums import Rarity
from app.domain.ev import EvaluationEngine
from app.domain.models import RecommendationPreferences
from app.domain.prediction import BaselineT7Predictor
from app.domain.recommender import RecommendationEngine
from app.domain.tradeup_rules import TradeUpRulesEngine


def test_recommender_returns_ranked_evaluations():
    catalog = sample_catalog()
    rules = TradeUpRulesEngine(catalog)
    evaluator = EvaluationEngine(rules, BaselineT7Predictor())
    recommender = RecommendationEngine(catalog, evaluator)

    results = recommender.recommend(
        RecommendationPreferences(
            budget=100,
            target_rarity=Rarity.CLASSIFIED,
            min_roi=-1,
            max_loss_probability=1,
        ),
        sample_quotes(),
    )

    assert results
    assert results[0].total_cost <= 100
    assert results[0].risk.p_loss >= 0
    assert results[0].risk.var_95 <= max(
        item.net_t7_value - results[0].total_cost for item in results[0].outcomes
    )

