from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime
from .enums import ContractKind, Rarity, RiskLevel, SpecialKind, Wear, wear_from_float


@dataclass(frozen=True)
class SkinTemplate:
    id: str
    market_hash_base: str
    collection: str
    rarity: Rarity
    min_float: float
    max_float: float
    source_good_id: int | None = None
    localized_name: str | None = None
    image_url: str | None = None
    stattrak_eligible: bool = True
    is_souvenir: bool = False
    is_contraband: bool = False
    special_kind: SpecialKind = SpecialKind.NONE

    def market_hash_name(self, wear: Wear | None = None, stattrak: bool = False) -> str:
        if self.is_souvenir:
            prefix = "Souvenir "
        else:
            prefix = "StatTrak™ " if stattrak else ""
        if wear is None:
            return f"{prefix}{self.market_hash_base}"
        return f"{prefix}{self.market_hash_base} ({wear.value})"


@dataclass(frozen=True)
class Material:
    skin: SkinTemplate
    float_value: float
    buy_price: float
    platform: str = "buff"
    stattrak: bool = False
    liquidity: int = 0

    @property
    def normalized_float(self) -> float:
        span = self.skin.max_float - self.skin.min_float
        if span <= 0:
            raise ValueError(f"Invalid float cap for {self.skin.market_hash_base}.")
        return (self.float_value - self.skin.min_float) / span

    @property
    def wear(self) -> Wear:
        return wear_from_float(self.float_value)


@dataclass(frozen=True)
class Outcome:
    skin: SkinTemplate
    probability: float
    output_float: float
    stattrak: bool = False

    @property
    def wear(self) -> Wear:
        return wear_from_float(self.output_float)

    @property
    def market_hash_name(self) -> str:
        return self.skin.market_hash_name(self.wear, self.stattrak)

    @property
    def is_souvenir_result(self) -> bool:
        return self.skin.is_souvenir


@dataclass(frozen=True)
class MarketQuote:
    market_hash_name: str
    platform: str
    sell_price: float
    sell_num: int = 0
    buy_price: float | None = None
    buy_num: int = 0
    turnover_7d: int = 0
    updated_at: datetime | None = None

    @property
    def effective_buy_price(self) -> float:
        return self.buy_price if self.buy_price is not None else self.sell_price


@dataclass(frozen=True)
class PriceHistory:
    market_hash_name: str
    timestamps: list[int]
    prices: list[float]
    volumes: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class PredictionInterval:
    p05: float
    p50: float
    p95: float
    confidence: float
    model_name: str = "baseline"
    expected_return: float = 0.0
    alpha_return: float = 0.0
    volatility: float = 0.0
    sharpe: float = 0.0
    max_drawdown: float = 0.0
    factor_score: float = 0.0


@dataclass(frozen=True)
class PricedOutcome:
    outcome: Outcome
    current_quote: MarketQuote | None
    prediction: PredictionInterval
    net_t7_value: float
    net_static_value: float
    liquidity_discount: float


@dataclass(frozen=True)
class RiskReport:
    p_loss: float
    worst_loss: float
    var_95: float
    cvar_95: float
    liquidity_risk: str
    float_edge_risk: str
    model_confidence: float
    data_quality_risk: str
    # ── 以下均带默认值 ──
    best_result: float = 0.0
    expected_return: float = 0.0
    alpha_return: float = 0.0
    volatility: float = 0.0
    sharpe: float = 0.0
    sortino: float = 0.0
    max_drawdown: float = 0.0
    profit_probability: float = 0.0
    junk_ratio: float = 0.0
    concentration: float = 0.0
    conservative_ev: float = 0.0
    optimistic_ev: float = 0.0


@dataclass(frozen=True)
class RecipeEvaluation:
    recipe_id: str
    kind: ContractKind
    total_cost: float
    static_ev: float
    static_profit: float
    t7_ev: float
    t7_profit: float
    t7_roi: float
    score: float
    risk: RiskReport
    materials: list[Material]
    outcomes: list[PricedOutcome]
    static_roi: float = 0.0
    conservative_t7_ev: float = 0.0
    optimistic_t7_ev: float = 0.0
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RecommendationPreferences:
    budget: float
    target_rarity: Rarity
    platform: str = "buff"
    risk_level: RiskLevel = RiskLevel.BALANCED
    allow_special: bool = False
    min_liquidity: int = 5
    min_roi: float = -1.0
    max_loss_probability: float = 1.0
    enable_float_targeting: bool = True
    stattrak: bool = False
    limit: int = 10
    collection: str | None = None


@dataclass
class Catalog:
    skins: list[SkinTemplate]

    def by_collection(self, collection: str) -> list[SkinTemplate]:
        return [skin for skin in self.skins if skin.collection == collection]

    def collections(self) -> list[str]:
        return sorted({skin.collection for skin in self.skins})

    def input_candidates(self, collection: str, rarity: Rarity) -> list[SkinTemplate]:
        def is_special_marker(skin: SkinTemplate) -> bool:
            name = f"{skin.localized_name or ''} {skin.market_hash_base or ''}"
            return (
                skin.special_kind != SpecialKind.NONE
                or skin.market_hash_base.startswith("★")
                or "（★）" in name
            )

        return [
            skin
            for skin in self.by_collection(collection)
            if skin.rarity == rarity
            and not skin.is_contraband
            and not is_special_marker(skin)
        ]

    def output_candidates(
        self,
        collection: str,
        input_rarity: Rarity,
        kind: ContractKind,
        stattrak: bool = False,
    ) -> list[SkinTemplate]:
        if kind == ContractKind.SPECIAL_COVERT:
            def special_text(skin: SkinTemplate) -> str:
                return f"{skin.localized_name or ''} {skin.market_hash_base or ''}"

            def is_glove(skin: SkinTemplate) -> bool:
                text = special_text(skin)
                return skin.special_kind == SpecialKind.GLOVE or "Gloves" in text or "手套" in text

            def is_knife(skin: SkinTemplate) -> bool:
                text = special_text(skin)
                return (
                    skin.special_kind == SpecialKind.KNIFE
                    or "Knife" in text
                    or "匕首" in text
                    or (skin.market_hash_base.startswith("★") and not is_glove(skin))
                )

            outputs = [skin for skin in self.by_collection(collection) if is_knife(skin) or is_glove(skin)]
            if stattrak:
                outputs = [skin for skin in outputs if is_knife(skin)]
            deduped: dict[str, SkinTemplate] = {}
            for skin in outputs:
                normal_skin = skin if not skin.is_souvenir else replace(skin, is_souvenir=False)
                key = normal_skin.localized_name or normal_skin.market_hash_base
                deduped.setdefault(key, normal_skin)
            return list(deduped.values())

        from .enums import next_rarity

        target = next_rarity(input_rarity)
        if target is None:
            return []
        return [
            skin if not skin.is_souvenir else replace(skin, is_souvenir=False)
            for skin in self.by_collection(collection)
            if skin.rarity == target and skin.special_kind == SpecialKind.NONE
        ]
