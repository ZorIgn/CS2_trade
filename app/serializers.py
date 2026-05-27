from __future__ import annotations

from dataclasses import asdict
from app.domain.models import Material, RecipeEvaluation


def material_to_dict(material: Material) -> dict:
    return {
        "skin_id": material.skin.id,
        "market_hash_base": material.skin.market_hash_base,
        "collection": material.skin.collection,
        "rarity": material.skin.rarity.value,
        "float_value": material.float_value,
        "normalized_float": material.normalized_float,
        "wear": material.wear.value,
        "buy_price": material.buy_price,
        "platform": material.platform,
        "stattrak": material.stattrak,
        "liquidity": material.liquidity,
    }


def evaluation_to_dict(evaluation: RecipeEvaluation) -> dict:
    return {
        "recipe_id": evaluation.recipe_id,
        "kind": evaluation.kind.value,
        "total_cost": round(evaluation.total_cost, 4),
        "static_ev": round(evaluation.static_ev, 4),
        "static_profit": round(evaluation.static_profit, 4),
        "t7_ev": round(evaluation.t7_ev, 4),
        "t7_profit": round(evaluation.t7_profit, 4),
        "t7_roi": round(evaluation.t7_roi, 6),
        "score": round(evaluation.score, 4),
        "risk": asdict(evaluation.risk),
        "materials": [material_to_dict(material) for material in evaluation.materials],
        "outcomes": [
            {
                "skin_id": item.outcome.skin.id,
                "market_hash_name": item.outcome.market_hash_name,
                "collection": item.outcome.skin.collection,
                "rarity": item.outcome.skin.rarity.value,
                "probability": round(item.outcome.probability, 6),
                "output_float": round(item.outcome.output_float, 8),
                "wear": item.outcome.wear.value,
                "current_price": item.current_quote.sell_price if item.current_quote else None,
                "sell_num": item.current_quote.sell_num if item.current_quote else 0,
                "buy_price": item.current_quote.buy_price if item.current_quote else None,
                "buy_num": item.current_quote.buy_num if item.current_quote else 0,
                "turnover_7d": item.current_quote.turnover_7d if item.current_quote else 0,
                "t7_prediction": asdict(item.prediction),
                "net_static_value": round(item.net_static_value, 4),
                "net_t7_value": round(item.net_t7_value, 4),
                "liquidity_discount": round(item.liquidity_discount, 6),
            }
            for item in evaluation.outcomes
        ],
        "warnings": evaluation.warnings,
    }

