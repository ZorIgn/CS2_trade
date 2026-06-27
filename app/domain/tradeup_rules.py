from __future__ import annotations

from collections import Counter
from .enums import ContractKind, Rarity
from .models import Catalog, Material, Outcome


class TradeUpRuleError(ValueError):
    pass


class TradeUpRulesEngine:
    def __init__(self, catalog: Catalog):
        self.catalog = catalog

    def infer_kind(self, materials: list[Material]) -> ContractKind:
        if len(materials) == 5 and all(m.skin.rarity == Rarity.COVERT for m in materials):
            return ContractKind.SPECIAL_COVERT
        if len(materials) == 10:
            return ContractKind.REGULAR
        raise TradeUpRuleError("A recipe must contain 10 regular inputs or 5 Covert inputs.")

    def validate(self, materials: list[Material]) -> ContractKind:
        if not materials:
            raise TradeUpRuleError("Recipe has no materials.")

        kind = self.infer_kind(materials)
        rarity = materials[0].skin.rarity
        stattrak = materials[0].stattrak

        for material in materials:
            if material.skin.rarity != rarity:
                raise TradeUpRuleError("All materials must share the same rarity.")
            if material.stattrak != stattrak:
                raise TradeUpRuleError("StatTrak and normal/Souvenir inputs cannot be mixed.")
            if material.stattrak and (material.skin.is_souvenir or not material.skin.stattrak_eligible):
                raise TradeUpRuleError("This material cannot be used as a StatTrak input.")
            if material.skin.is_contraband:
                raise TradeUpRuleError("Contraband items cannot be used in trade-up contracts.")
            if not material.skin.min_float <= material.float_value <= material.skin.max_float:
                raise TradeUpRuleError(
                    f"{material.skin.market_hash_base} float is outside its paint cap."
                )

        if kind == ContractKind.REGULAR and rarity == Rarity.COVERT:
            raise TradeUpRuleError("Covert inputs use the 5-item special contract.")

        return kind

    def calculate_outcomes(self, materials: list[Material]) -> tuple[ContractKind, list[Outcome]]:
        kind = self.validate(materials)
        n = len(materials)
        input_rarity = materials[0].skin.rarity
        stattrak = materials[0].stattrak
        avg_normalized = sum(m.normalized_float for m in materials) / n
        counts = Counter(m.skin.collection for m in materials)

        outcomes_by_id: dict[str, Outcome] = {}
        for collection, count in counts.items():
            candidates = self.catalog.output_candidates(collection, input_rarity, kind, stattrak)
            if not candidates:
                raise TradeUpRuleError(
                    f"No eligible outputs for collection={collection}, rarity={input_rarity}."
                )

            collection_weight = count / n
            per_output_probability = collection_weight / len(candidates)
            for candidate in candidates:
                output_float = candidate.min_float + avg_normalized * (
                    candidate.max_float - candidate.min_float
                )
                previous = outcomes_by_id.get(candidate.id)
                probability = per_output_probability
                if previous is not None:
                    probability += previous.probability
                outcomes_by_id[candidate.id] = Outcome(
                    skin=candidate,
                    probability=probability,
                    output_float=output_float,
                    stattrak=stattrak,
                )

        outcomes = sorted(
            outcomes_by_id.values(),
            key=lambda outcome: (outcome.skin.collection, outcome.skin.market_hash_base),
        )
        probability_sum = sum(outcome.probability for outcome in outcomes)
        if abs(probability_sum - 1.0) > 1e-6:
            raise TradeUpRuleError(f"Outcome probabilities sum to {probability_sum:.6f}.")
        return kind, outcomes
