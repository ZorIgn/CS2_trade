from __future__ import annotations

from .enums import ContractKind, RiskLevel, distance_to_wear_boundary
from .models import (
    MarketQuote,
    Material,
    PricedOutcome,
    PriceHistory,
    RecipeEvaluation,
    RiskReport,
)
from .prediction import T7Predictor
from .tradeup_rules import TradeUpRulesEngine


class EvaluationEngine:
    def __init__(
        self,
        rules: TradeUpRulesEngine,
        predictor: T7Predictor,
        platform_fee_bps: int = 250,
        liquidity_discount_bps: int = 80,
        history_provider=None,
        market_history_provider=None,
    ):
        self.rules = rules
        self.predictor = predictor
        self.platform_fee = platform_fee_bps / 10_000
        self.base_liquidity_discount = liquidity_discount_bps / 10_000
        self.history_provider = history_provider
        self.market_history_provider = market_history_provider

    def evaluate(
        self,
        recipe_id: str,
        materials: list[Material],
        quotes: dict[str, MarketQuote],
        histories: dict[str, PriceHistory] | None = None,
        risk_level: RiskLevel = RiskLevel.BALANCED,
    ) -> RecipeEvaluation:
        histories = histories or {}
        kind, outcomes = self.rules.calculate_outcomes(materials)
        total_cost = sum(material.buy_price for material in materials)
        priced_outcomes: list[PricedOutcome] = []
        warnings: list[str] = []
        market_history = (
            self.market_history_provider(materials[0].platform)
            if self.market_history_provider is not None and materials
            else None
        )

        for outcome in outcomes:
            quote = quotes.get(outcome.market_hash_name)
            if quote is None:
                warnings.append(f"Missing market quote for {outcome.market_hash_name}.")
                fallback = MarketQuote(
                    market_hash_name=outcome.market_hash_name,
                    platform=materials[0].platform,
                    sell_price=0.01,
                )
                quote = fallback
            history = histories.get(outcome.market_hash_name)
            if history is None and self.history_provider is not None:
                history = self.history_provider(outcome.market_hash_name)
            prediction = self.predictor.predict(quote, history, market_history)
            liquidity_discount = self._liquidity_discount(quote)
            net_static = quote.sell_price * (1 - self.platform_fee - liquidity_discount)
            net_t7 = prediction.p50 * (1 - self.platform_fee - liquidity_discount)
            priced_outcomes.append(
                PricedOutcome(
                    outcome=outcome,
                    current_quote=quote,
                    prediction=prediction,
                    net_t7_value=net_t7,
                    net_static_value=net_static,
                    liquidity_discount=liquidity_discount,
                )
            )

        static_value = sum(
            item.outcome.probability * item.net_static_value for item in priced_outcomes
        )
        static_profit = static_value - total_cost
        static_roi = static_profit / total_cost if total_cost else 0.0
        t7_value = sum(item.outcome.probability * item.net_t7_value for item in priced_outcomes)
        t7_profit = t7_value - total_cost
        t7_roi = t7_profit / total_cost if total_cost else 0.0
        # P05/P95 情景
        conservative_t7 = sum(
            item.outcome.probability * (item.prediction.p05 * (1 - self.platform_fee - item.liquidity_discount))
            for item in priced_outcomes
        )
        optimistic_t7 = sum(
            item.outcome.probability * (item.prediction.p95 * (1 - self.platform_fee - item.liquidity_discount))
            for item in priced_outcomes
        )
        risk = self._risk_report(total_cost, priced_outcomes)
        score = self._score(t7_profit, t7_roi, risk, risk_level)

        return RecipeEvaluation(
            recipe_id=recipe_id,
            kind=kind,
            total_cost=total_cost,
            static_ev=static_value,
            static_profit=static_profit,
            static_roi=static_roi,
            t7_ev=t7_value,
            t7_profit=t7_profit,
            t7_roi=t7_roi,
            conservative_t7_ev=conservative_t7,
            optimistic_t7_ev=optimistic_t7,
            score=score,
            risk=risk,
            materials=materials,
            outcomes=priced_outcomes,
            warnings=warnings,
        )

    def _liquidity_discount(self, quote: MarketQuote) -> float:
        depth = max(quote.sell_num, 0) + max(quote.buy_num, 0) + max(quote.turnover_7d, 0)
        if depth >= 100:
            return self.base_liquidity_discount * 0.5
        if depth >= 25:
            return self.base_liquidity_discount
        if depth >= 5:
            return self.base_liquidity_discount * 2.5
        return self.base_liquidity_discount * 5

    def _risk_report(self, total_cost: float, outcomes: list[PricedOutcome]) -> RiskReport:
        import math
        weighted = sorted(
            [(item.net_t7_value - total_cost, item.outcome.probability, item) for item in outcomes],
            key=lambda row: row[0],
        )
        p_loss = sum(prob for profit, prob, _ in weighted if profit < 0)
        profit_prob = sum(prob for profit, prob, _ in weighted if profit > 0)
        worst_loss = weighted[0][0] if weighted else 0.0
        best_result = weighted[-1][0] if weighted else 0.0
        var_95 = self._weighted_quantile(weighted, 0.05)
        cvar_95 = self._weighted_tail_mean(weighted, 0.05)
        # 垃圾结果占比：产物价值 < 成本50%的概率
        junk_ratio = sum(prob for profit, prob, _ in weighted if profit < -total_cost * 0.5)
        # 产物集中度：HHI (Herfindahl-Hirschman Index)
        hhi = sum(item.outcome.probability ** 2 for item in outcomes) if outcomes else 0.0
        concentration = hhi
        # 流动性
        min_depth = min(
            (
                (item.current_quote.sell_num if item.current_quote else 0)
                + (item.current_quote.buy_num if item.current_quote else 0)
                + (item.current_quote.turnover_7d if item.current_quote else 0)
            )
            for item in outcomes
        )
        liquidity_risk = "low" if min_depth >= 50 else "medium" if min_depth >= 10 else "high"
        min_boundary_distance = min(
            distance_to_wear_boundary(item.outcome.output_float) for item in outcomes
        )
        if min_boundary_distance <= 0.0005:
            float_edge_risk = "high"
        elif min_boundary_distance <= 0.002:
            float_edge_risk = "medium"
        else:
            float_edge_risk = "low"
        confidence = (
            sum(item.outcome.probability * item.prediction.confidence for item in outcomes)
            if outcomes
            else 0.0
        )
        expected_return = (
            sum(item.outcome.probability * item.prediction.expected_return for item in outcomes)
            if outcomes
            else 0.0
        )
        alpha_return = (
            sum(item.outcome.probability * item.prediction.alpha_return for item in outcomes)
            if outcomes
            else 0.0
        )
        volatility = (
            sum(item.outcome.probability * item.prediction.volatility for item in outcomes)
            if outcomes
            else 0.0
        )
        sharpe = expected_return / volatility if volatility > 0 else 0.0
        # Sortino：仅下行波动
        dsq = sum(
            (profit / total_cost) ** 2 * prob
            for profit, prob, _ in weighted if profit < 0
        ) if total_cost > 0 else 0.0
        down = math.sqrt(dsq)
        sortino = expected_return / down if down > 0 else 0.0
        max_drawdown = (
            sum(item.outcome.probability * item.prediction.max_drawdown for item in outcomes)
            if outcomes
            else 0.0
        )
        data_quality_risk = "low" if confidence >= 0.7 else "medium" if confidence >= 0.45 else "high"
        # 保守/乐观情景
        cons_ev = sum(
            item.outcome.probability * (item.prediction.p05 * (1 - self.platform_fee - item.liquidity_discount))
            for item in outcomes
        )
        opt_ev = sum(
            item.outcome.probability * (item.prediction.p95 * (1 - self.platform_fee - item.liquidity_discount))
            for item in outcomes
        )
        return RiskReport(
            p_loss=p_loss,
            worst_loss=worst_loss,
            best_result=best_result,
            var_95=var_95,
            cvar_95=cvar_95,
            liquidity_risk=liquidity_risk,
            float_edge_risk=float_edge_risk,
            model_confidence=confidence,
            data_quality_risk=data_quality_risk,
            expected_return=expected_return,
            alpha_return=alpha_return,
            volatility=volatility,
            sharpe=sharpe,
            sortino=sortino,
            max_drawdown=max_drawdown,
            profit_probability=profit_prob,
            junk_ratio=junk_ratio,
            concentration=concentration,
            conservative_ev=cons_ev,
            optimistic_ev=opt_ev,
        )

    @staticmethod
    def _weighted_quantile(weighted: list[tuple[float, float, PricedOutcome]], q: float) -> float:
        cumulative = 0.0
        for profit, probability, _ in weighted:
            cumulative += probability
            if cumulative >= q:
                return profit
        return weighted[-1][0] if weighted else 0.0

    @staticmethod
    def _weighted_tail_mean(weighted: list[tuple[float, float, PricedOutcome]], q: float) -> float:
        remaining = q
        weighted_sum = 0.0
        for profit, probability, _ in weighted:
            take = min(probability, remaining)
            weighted_sum += profit * take
            remaining -= take
            if remaining <= 1e-12:
                break
        return weighted_sum / q if q > 0 else 0.0

    @staticmethod
    def _score(
        t7_profit: float,
        t7_roi: float,
        risk: RiskReport,
        risk_level: RiskLevel,
    ) -> float:
        risk_weight = {
            RiskLevel.CONSERVATIVE: 1.7,
            RiskLevel.BALANCED: 1.0,
            RiskLevel.AGGRESSIVE: 0.55,
        }[risk_level]
        liquidity_penalty = {"low": 0.0, "medium": 20.0, "high": 60.0}[risk.liquidity_risk]
        float_penalty = {"low": 0.0, "medium": 10.0, "high": 35.0}[risk.float_edge_risk]
        model_penalty = (1 - risk.model_confidence) * 35.0
        alpha_bonus = risk.alpha_return * 100
        sharpe_bonus = risk.sharpe * 6
        return (
            t7_profit
            + t7_roi * 100
            + alpha_bonus
            + sharpe_bonus
            - risk_weight * abs(min(risk.var_95, 0.0))
            - liquidity_penalty
            - float_penalty
            - model_penalty
        )
