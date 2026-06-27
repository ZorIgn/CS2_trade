from __future__ import annotations

from .enums import ContractKind, Rarity, RiskLevel, previous_rarity, wear_from_float
from .ev import EvaluationEngine
from .models import (
    Catalog,
    MarketQuote,
    Material,
    RecommendationPreferences,
    RecipeEvaluation,
    SkinTemplate,
)


class RecommendationEngine:
    def __init__(self, catalog: Catalog, evaluator: EvaluationEngine):
        self.catalog = catalog
        self.evaluator = evaluator

    def recommend(
        self,
        preferences: RecommendationPreferences,
        quotes: dict[str, MarketQuote],
    ) -> list[RecipeEvaluation]:
        input_rarity = previous_rarity(preferences.target_rarity)
        if input_rarity is None:
            return []
        if preferences.target_rarity == Rarity.EXTRAORDINARY and not preferences.allow_special:
            return []

        contract_size = 5 if preferences.target_rarity == Rarity.EXTRAORDINARY else 10
        kind = (
            ContractKind.SPECIAL_COVERT
            if preferences.target_rarity == Rarity.EXTRAORDINARY
            else ContractKind.REGULAR
        )
        candidates: list[RecipeEvaluation] = []

        collections = (
            [preferences.collection]
            if preferences.collection
            else self.catalog.collections()
        )
        for collection in collections:
            if collection not in self.catalog.collections():
                continue
            inputs = self.catalog.input_candidates(collection, input_rarity)
            outputs = self.catalog.output_candidates(
                collection, input_rarity, kind, preferences.stattrak
            )
            if not inputs or not outputs:
                continue

            material_options = self._material_options(inputs, quotes, preferences)
            if not material_options:
                continue

            for material in material_options:
                materials = [material] * contract_size
                total_cost = material.buy_price * contract_size
                if total_cost > preferences.budget:
                    continue

                recipe_quotes = self._quotes_for_outputs(outputs, quotes, material.stattrak)
                evaluation = self.evaluator.evaluate(
                    recipe_id=(
                        f"{collection}:{input_rarity.value}:{contract_size}:"
                        f"{material.skin.market_hash_base}"
                    ),
                    materials=materials,
                    quotes=recipe_quotes,
                    risk_level=preferences.risk_level,
                )
                if not self._passes_filters(evaluation, preferences):
                    continue
                candidates.append(evaluation)

        return sorted(candidates, key=lambda item: item.score, reverse=True)[: preferences.limit]

    def _material_options(
        self,
        inputs: list[SkinTemplate],
        quotes: dict[str, MarketQuote],
        preferences: RecommendationPreferences,
    ) -> list[Material]:
        material_options: list[Material] = []
        for skin in inputs:
            float_value = self._target_input_float(skin, preferences.enable_float_targeting)
            wear = wear_from_float(float_value)
            market_hash = skin.market_hash_name(wear, preferences.stattrak)
            quote = quotes.get(market_hash)
            if quote is None or quote.sell_num < preferences.min_liquidity:
                continue
            material_options.append(
                Material(
                    skin=skin,
                    float_value=float_value,
                    buy_price=quote.sell_price,
                    platform=preferences.platform,
                    stattrak=preferences.stattrak,
                    liquidity=quote.sell_num,
                )
            )
        material_options.sort(key=lambda material: material.buy_price)
        deduped: list[Material] = []
        seen_base: set[str] = set()
        for material in material_options:
            key = material.skin.localized_name or material.skin.market_hash_base
            if key in seen_base:
                continue
            seen_base.add(key)
            deduped.append(material)
        return deduped[:4]

    @staticmethod
    def _target_input_float(skin: SkinTemplate, enable_float_targeting: bool) -> float:
        span = skin.max_float - skin.min_float
        if enable_float_targeting:
            return skin.min_float + span * 0.04
        return skin.min_float + span * 0.35

    @staticmethod
    def _quotes_for_outputs(
        outputs: list[SkinTemplate],
        quotes: dict[str, MarketQuote],
        stattrak: bool,
    ) -> dict[str, MarketQuote]:
        selected: dict[str, MarketQuote] = {}
        for output in outputs:
            for quote_hash, quote in quotes.items():
                if quote_hash.startswith(output.market_hash_name(stattrak=stattrak)):
                    selected[quote_hash] = quote
            for quote_hash, quote in quotes.items():
                if output.market_hash_base in quote_hash:
                    selected[quote_hash] = quote
        return selected

    @staticmethod
    def _passes_filters(
        evaluation: RecipeEvaluation, preferences: RecommendationPreferences
    ) -> bool:
        if evaluation.t7_roi < preferences.min_roi:
            return False
        if evaluation.risk.p_loss > preferences.max_loss_probability:
            return False
        if preferences.risk_level == RiskLevel.CONSERVATIVE:
            return evaluation.risk.liquidity_risk != "high" and evaluation.risk.var_95 > -0.20 * evaluation.total_cost
        return True
