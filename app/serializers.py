"""Serializers for API responses consumed by the web client."""

from __future__ import annotations

import math
from dataclasses import asdict

from app.domain.models import Material, RecipeEvaluation


def material_to_dict(material: Material) -> dict:
    return {
        "skin_id": material.skin.id,
        "market_hash_base": material.skin.market_hash_base,
        "localized_name": material.skin.localized_name,
        "image_url": material.skin.image_url,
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
    risk = asdict(evaluation.risk)
    outcomes = _outcomes_to_list(evaluation)
    trading = _build_trading_metrics(evaluation, risk, outcomes)
    factors = _build_factor_decomposition(evaluation)
    return {
        "recipe_id": evaluation.recipe_id,
        "kind": evaluation.kind.value,
        "total_cost": round(evaluation.total_cost, 4),
        "static_ev": round(evaluation.static_ev, 4),
        "static_profit": round(evaluation.static_profit, 4),
        "static_roi": round(evaluation.static_roi, 6),
        "t7_ev": round(evaluation.t7_ev, 4),
        "t7_profit": round(evaluation.t7_profit, 4),
        "t7_roi": round(evaluation.t7_roi, 6),
        "conservative_t7_ev": round(evaluation.conservative_t7_ev, 4),
        "optimistic_t7_ev": round(evaluation.optimistic_t7_ev, 4),
        "score": round(evaluation.score, 4),
        "risk": risk,
        "trading_metrics": trading,
        "factor_decomposition": factors,
        "trading_recommendation": _recommendation(trading, risk, evaluation),
        "materials": [material_to_dict(material) for material in evaluation.materials],
        "outcomes": outcomes,
        "warnings": evaluation.warnings,
    }


def _outcomes_to_list(evaluation: RecipeEvaluation) -> list[dict]:
    items: list[dict] = []
    for item in evaluation.outcomes:
        prediction = asdict(item.prediction)
        quote = item.current_quote
        items.append(
            {
                "skin_id": item.outcome.skin.id,
                "market_hash_name": item.outcome.market_hash_name,
                "localized_name": item.outcome.skin.localized_name,
                "image_url": item.outcome.skin.image_url,
                "collection": item.outcome.skin.collection,
                "rarity": item.outcome.skin.rarity.value,
                "probability": round(item.outcome.probability, 6),
                "output_float": round(item.outcome.output_float, 8),
                "wear": item.outcome.wear.value,
                "current_price": quote.sell_price if quote else None,
                "sell_num": quote.sell_num if quote else 0,
                "buy_price": quote.buy_price if quote else None,
                "buy_num": quote.buy_num if quote else 0,
                "turnover_7d": quote.turnover_7d if quote else 0,
                "t7_prediction": prediction,
                "net_static_value": round(item.net_static_value, 4),
                "net_t7_value": round(item.net_t7_value, 4),
                "liquidity_discount": round(item.liquidity_discount, 6),
            }
        )
    return items


def _build_trading_metrics(
    evaluation: RecipeEvaluation,
    risk: dict,
    outcomes: list[dict],
) -> dict:
    total_cost = evaluation.total_cost
    expected_return = float(risk.get("expected_return", 0.0) or 0.0)
    alpha_return = float(risk.get("alpha_return", 0.0) or 0.0)
    sharpe = float(risk.get("sharpe", 0.0) or 0.0)
    volatility = float(risk.get("volatility", 0.0) or 0.0)
    max_dd = float(risk.get("max_drawdown", 0.0) or 0.0)
    sortino = float(risk.get("sortino", 0.0) or _calc_sortino(outcomes, total_cost, expected_return))

    var_95 = float(risk.get("var_95", 0.0) or 0.0)
    cvar_95 = float(risk.get("cvar_95", 0.0) or 0.0)
    var_99 = _weighted_var(outcomes, total_cost, 0.01)
    cvar_99 = _weighted_cvar(outcomes, total_cost, 0.01)

    loss_prob = float(risk.get("p_loss", 0.0) or 0.0)
    win_prob = max(0.0, 1.0 - loss_prob)
    ev_prob = sum(o["probability"] for o in outcomes if o["net_t7_value"] > total_cost)
    liq_score, turnover_score = _liquidity_scores(outcomes)

    return {
        "expected_return": round(expected_return, 6),
        "alpha_return": round(alpha_return, 6),
        "beta_return": round(expected_return - alpha_return, 6),
        "volatility": round(volatility, 6),
        "sharpe_ratio": round(sharpe, 6),
        "sortino_ratio": round(sortino, 6),
        "max_drawdown": round(max_dd, 6),
        "var_95": round(var_95, 4),
        "cvar_95": round(cvar_95, 4),
        "var_99": round(var_99, 4),
        "cvar_99": round(cvar_99, 4),
        "win_probability": round(win_prob, 6),
        "loss_probability": round(loss_prob, 6),
        "ev_probability": round(ev_prob, 6),
        "liquidity_score": round(liq_score, 6),
        "turnover_score": round(turnover_score, 6),
        "model_confidence": round(float(risk.get("model_confidence", 0.0) or 0.0), 6),
        "profit_probability": round(float(risk.get("profit_probability", win_prob) or 0.0), 6),
        "junk_ratio": round(float(risk.get("junk_ratio", 0.0) or 0.0), 6),
        "concentration": round(float(risk.get("concentration", 0.0) or 0.0), 6),
    }


def _build_factor_decomposition(evaluation: RecipeEvaluation) -> dict:
    if not evaluation.outcomes:
        return _empty_factors()
    avg_beta = sum(
        (item.prediction.expected_return - item.prediction.alpha_return)
        * item.outcome.probability
        for item in evaluation.outcomes
    )
    avg_momentum = sum(
        _momentum(item.current_quote, item.prediction) * item.outcome.probability
        for item in evaluation.outcomes
    )
    avg_volatility = sum(
        item.prediction.volatility * item.outcome.probability
        for item in evaluation.outcomes
    )
    avg_liquidity = sum(
        _liq_factor(item.current_quote) * item.outcome.probability
        for item in evaluation.outcomes
    )
    avg_spread = sum(
        _spread_factor(item.current_quote) * item.outcome.probability
        for item in evaluation.outcomes
    )
    return {
        "market_beta": round(avg_beta, 6),
        "momentum": round(avg_momentum, 6),
        "reversal": round(-avg_momentum, 6),
        "volatility": round(avg_volatility, 6),
        "liquidity": round(avg_liquidity, 6),
        "spread": round(avg_spread, 6),
    }


def _recommendation(trading: dict, risk: dict, evaluation: RecipeEvaluation) -> str:
    if evaluation.total_cost <= 0:
        return "材料成本无效，无法评估。"
    if trading["model_confidence"] < 0.5:
        return "数据不足，建议先补齐该产物池的历史价格和实时盘口。"
    if trading["loss_probability"] > 0.7:
        return "高风险，不建议执行。"
    if trading["sharpe_ratio"] > 1.5 and trading["alpha_return"] > 0.05:
        return "强烈推荐执行：高 Alpha、高风险调整收益。"
    if trading["sharpe_ratio"] > 0.8 and trading["alpha_return"] > 0.02:
        return "推荐执行：正期望且风险收益比较好。"
    if trading["sharpe_ratio"] > 0.3:
        return "可以考虑执行，但需要控制仓位并关注流动性。"
    if evaluation.t7_roi > 0 and trading["loss_probability"] < 0.6:
        return "谨慎执行：T+7 EV 为正，但风险调整收益一般。"
    return "不建议执行：收益风险比不足。"


def _calc_sortino(outcomes: list[dict], total_cost: float, expected_return: float) -> float:
    downside = 0.0
    for outcome in outcomes:
        ret = (
            (outcome["net_t7_value"] - total_cost) / total_cost
            if total_cost > 0
            else 0.0
        )
        if ret < 0:
            downside += (ret**2) * outcome["probability"]
    downside_vol = math.sqrt(downside)
    return expected_return / downside_vol if downside_vol > 0 else 0.0


def _weighted_var(outcomes: list[dict], total_cost: float, q: float) -> float:
    sorted_profits = sorted(
        [(outcome["net_t7_value"] - total_cost, outcome["probability"]) for outcome in outcomes],
        key=lambda row: row[0],
    )
    cumulative = 0.0
    for profit, probability in sorted_profits:
        cumulative += probability
        if cumulative >= q:
            return profit
    return sorted_profits[-1][0] if sorted_profits else 0.0


def _weighted_cvar(outcomes: list[dict], total_cost: float, q: float) -> float:
    sorted_profits = sorted(
        [(outcome["net_t7_value"] - total_cost, outcome["probability"]) for outcome in outcomes],
        key=lambda row: row[0],
    )
    remaining = q
    total = 0.0
    for profit, probability in sorted_profits:
        take = min(probability, remaining)
        total += profit * take
        remaining -= take
        if remaining <= 0:
            break
    return total / q if q > 0 else 0.0


def _liquidity_scores(outcomes: list[dict]) -> tuple[float, float]:
    if not outcomes:
        return 0.0, 0.0
    total_depth = sum(
        outcome.get("sell_num", 0) + (outcome.get("buy_num") or 0)
        for outcome in outcomes
    )
    total_turnover = sum(outcome.get("turnover_7d", 0) for outcome in outcomes)
    count = len(outcomes)
    return (
        min(total_depth / (count * 20), 1.0),
        min(total_turnover / (count * 50), 1.0),
    )


def _momentum(quote, prediction) -> float:
    if quote is None or quote.sell_price <= 0:
        return 0.0
    return (prediction.p50 - quote.sell_price) / quote.sell_price


def _liq_factor(quote) -> float:
    if quote is None:
        return 0.0
    depth = quote.sell_num + (quote.buy_num or 0) + quote.turnover_7d
    return math.log(depth + 1) / 10.0


def _spread_factor(quote) -> float:
    if quote is None or quote.sell_price <= 0 or not quote.buy_price:
        return 0.0
    return (quote.sell_price - quote.buy_price) / quote.sell_price


def _empty_factors() -> dict:
    return {
        "market_beta": 0.0,
        "momentum": 0.0,
        "reversal": 0.0,
        "volatility": 0.0,
        "liquidity": 0.0,
        "spread": 0.0,
    }
