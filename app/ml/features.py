"""因子特征工程 — 价格/成交/大盘/Alpha/炼金/风险六类因子

训练标签:
    y = log(price_t_plus_7 / price_today)    用于 T+7 分位数回归
"""

from __future__ import annotations

import math
import statistics

from app.domain.models import MarketQuote, PriceHistory

# ══════════════════════════════════════════════════════════════
# 全部特征列 (训练和推理共用)
# ══════════════════════════════════════════════════════════════

FEATURE_COLUMNS = [
    # ── 价格因子 ──
    "log_price",
    "ret_1",
    "ret_3",
    "ret_7",
    "ret_14",
    "ret_30",
    "price_percentile",
    # ── 成交因子 ──
    "volume_24h",
    "volume_7d",
    "volume_change_7d",
    "sell_num",
    "buy_num",
    "depth",
    "spread",
    # ── 大盘因子 ──
    "market_ret_7",
    "market_ret_14",
    "market_ret_30",
    "market_vol_7",
    "market_vol_14",
    "market_index_drawdown",
    # ── Alpha 因子 ──
    "alpha_7",
    "alpha_14",
    "alpha_30",
    "relative_strength_7",
    "relative_strength_14",
    # ── 炼金因子 ──
    "is_popular_material",
    "is_popular_output",
    "is_low_float",
    "near_float_boundary",
    "is_stattrak",
    "is_rare_collection",
    "recipe_usage_count",
    # ── 风险因子 ──
    "vol_7",
    "vol_14",
    "vol_30",
    "drawdown_30",
    "liquidity_risk_score",
    "price_gap_risk",
]


# ══════════════════════════════════════════════════════════════
# 数据库级别 feature matrix (训练用)
# ══════════════════════════════════════════════════════════════

def build_market_index(daily_df):
    """从日聚合数据构建大盘指数"""
    mkt = (
        daily_df
        .assign(log_price=lambda f: _log(f["sell_price"]))
        .groupby("dt", as_index=False)
        .agg(market_log_price=("log_price", "mean"),
             market_volume=("volume", "sum"))
        .sort_values("dt")
    )
    mkt["market_daily_ret"] = mkt["market_log_price"].diff()
    mkt["market_ret_7"]   = _clip(mkt["market_log_price"].diff(7),  -0.35, 0.35)
    mkt["market_ret_14"]  = _clip(mkt["market_log_price"].diff(14), -0.55, 0.55)
    mkt["market_ret_30"]  = _clip(mkt["market_log_price"].diff(30), -0.55, 0.55)
    mkt["market_vol_7"]   = _clip(mkt["market_daily_ret"].rolling(7).std(),  0.002, 0.25)
    mkt["market_vol_14"]  = _clip(mkt["market_daily_ret"].rolling(14).std(), 0.005, 0.20)
    mkt["market_index_drawdown"] = mkt["market_log_price"] - mkt["market_log_price"].rolling(30).max()
    return mkt


def build_alchemy_metadata(db_path: str) -> dict:
    """从数据库加载炼金因子元数据: 热门材料/产物/稀有收藏品等 (懒加载)"""
    import sqlite3
    meta: dict = {
        "popular_materials": set(),
        "popular_outputs": set(),
        "rare_collections": set(),
        "recipe_usage": {},
        "recipe_collection_usage": {},
    }
    try:
        conn = sqlite3.connect(db_path)
        cur = conn.execute("SELECT DISTINCT market_hash_base FROM skin_templates WHERE rarity IN ('covert','classified')")
        meta["popular_outputs"] = {r[0] for r in cur.fetchall() if r[0]}
        cur = conn.execute("SELECT DISTINCT market_hash_base FROM skin_templates WHERE rarity IN ('mil_spec','restricted')")
        meta["popular_materials"] = {r[0] for r in cur.fetchall() if r[0]}
        # 稀有收藏品: 皮肤模板数 < 5
        cur = conn.execute("""SELECT collection FROM skin_templates GROUP BY collection HAVING COUNT(*) < 5""")
        meta["rare_collections"] = {r[0] for r in cur.fetchall() if r[0]}
        conn.close()
    except Exception:
        pass
    try:
        from app.data.cs2_series_registry import get_by_id
        from app.domain.classic_recipes import ClassicRecipeManager

        usage: dict[str, int] = {}
        for recipe in ClassicRecipeManager().all_recipes():
            for mix in recipe.series_mix:
                series = get_by_id(mix.series_id)
                if series is None:
                    continue
                for name in [series.chinese_name, series.english_name, *series.aliases]:
                    key = _norm_collection(name)
                    usage[key] = usage.get(key, 0) + mix.ratio
        meta["recipe_collection_usage"] = usage
    except Exception:
        pass
    return meta


# ══════════════════════════════════════════════════════════════
# 运行时 feature row (LightGBMT7Predictor 用)
# ══════════════════════════════════════════════════════════════

def history_to_feature_row(
    quote: MarketQuote,
    history: PriceHistory | None,
    market_history: PriceHistory | None = None,
    alchemy_meta: dict | None = None,
) -> dict[str, float]:
    """从单个饰品的历史和当前报价构建特征行"""
    prices = [float(p) for p in (history.prices if history else []) if p and p > 0]
    volumes = [int(v or 0) for v in (history.volumes if history else [])]
    current = max(float(quote.sell_price), 0.01)
    if not prices:
        prices = [current]
    meta = alchemy_meta or {}

    # ── 价格 ──
    def ret(days: int) -> float:
        if len(prices) <= days: return 0.0
        return math.log(prices[-1] / max(prices[-1 - days], 0.01))
    log_price = math.log(current)
    price_pct = (sum(1 for p in prices[-30:] if p < prices[-1]) / max(len(prices[-30:]), 1)) if len(prices) >= 5 else 0.5

    # ── 收益序列 ──
    returns = [math.log(prices[i] / max(prices[i - 1], 0.01))
               for i in range(1, len(prices)) if prices[i - 1] > 0 and prices[i] > 0]

    def vol(days: int) -> float:
        s = returns[-days:] if len(returns) >= days else returns
        return statistics.pstdev(s) if len(s) >= 2 else 0.0 if not s else 0.02

    # ── 回撤 ──
    recent_30 = prices[-30:]
    peak30 = max(recent_30) if recent_30 else current
    drawdown = math.log(prices[-1] / peak30) if peak30 > 0 else 0.0

    # ── 成交量 ──
    vol_24h = float(volumes[-1]) if volumes else float(quote.turnover_7d / 7)
    vol_7d = float(sum(volumes[-7:])) if volumes else float(quote.turnover_7d)
    prev_7d = float(sum(volumes[-14:-7])) if len(volumes) >= 14 else vol_7d
    vol_change = (vol_7d - prev_7d) / max(prev_7d, 1) if prev_7d > 0 else 0.0

    # ── 价差 ──
    buy_price = quote.buy_price or quote.sell_price
    spread = max(quote.sell_price - buy_price, 0.0) / quote.sell_price if quote.sell_price else 0.0

    # ── 大盘 ──
    market = _market_features(market_history)

    # ── Alpha ──
    ret_7  = ret(7)
    ret_14 = ret(14)
    ret_30 = ret(30)
    alpha_7  = ret_7  - market["market_ret_7"]
    alpha_14 = ret_14 - market["market_ret_14"]
    alpha_30 = ret_30 - market["market_ret_30"]

    rs_7  = alpha_7  / max(market["market_vol_7"],  0.005)
    rs_14 = alpha_14 / max(market["market_vol_14"], 0.005)

    # ── 炼金 ──
    base_name = _base_name(quote.market_hash_name)
    is_pop_material = 1.0 if base_name in meta.get("popular_materials", set()) else 0.0
    is_pop_output   = 1.0 if base_name in meta.get("popular_outputs", set())   else 0.0
    # 磨损/边界因子：预测时无法精确知道每件的float，设为0，评估时由ev.py传入
    is_low_float = 0.0
    near_boundary = 0.0
    is_stattrak = 1.0 if "StatTrak" in quote.market_hash_name else 0.0
    col_name = _extract_collection(quote.market_hash_name)
    is_rare_coll = 1.0 if col_name in meta.get("rare_collections", set()) else 0.0
    recipe_usage = float(meta.get("recipe_usage", {}).get(base_name, 0))

    # ── 风险 ──
    vol_7  = vol(7)
    vol_14 = vol(14)
    vol_30 = vol(30)
    depth = float(quote.sell_num + (quote.buy_num or 0) + quote.turnover_7d)
    liq_risk = 1.0 / max(math.log(depth + 2), 0.1)  # 越低流动性越好
    price_gap = spread * max(vol_14, 0.005)  # 价差×波动 = 价差风险

    return {
        "log_price": log_price,
        "ret_1": ret(1), "ret_3": ret(3), "ret_7": ret_7,
        "ret_14": ret_14, "ret_30": ret_30,
        "price_percentile": price_pct,
        "volume_24h": vol_24h, "volume_7d": vol_7d,
        "volume_change_7d": vol_change,
        "sell_num": float(quote.sell_num), "buy_num": float(quote.buy_num or 0),
        "depth": depth, "spread": spread,
        "market_ret_7": market["market_ret_7"],
        "market_ret_14": market["market_ret_14"],
        "market_ret_30": market["market_ret_30"],
        "market_vol_7": market["market_vol_7"],
        "market_vol_14": market["market_vol_14"],
        "market_index_drawdown": market["market_index_drawdown"],
        "alpha_7": alpha_7, "alpha_14": alpha_14, "alpha_30": alpha_30,
        "relative_strength_7": rs_7, "relative_strength_14": rs_14,
        "is_popular_material": is_pop_material,
        "is_popular_output": is_pop_output,
        "is_low_float": is_low_float,
        "near_float_boundary": near_boundary,
        "is_stattrak": is_stattrak,
        "is_rare_collection": is_rare_coll,
        "recipe_usage_count": recipe_usage,
        "vol_7": vol_7, "vol_14": vol_14, "vol_30": vol_30,
        "drawdown_30": drawdown,
        "liquidity_risk_score": liq_risk,
        "price_gap_risk": price_gap,
    }


# ══════════════════════════════════════════════════════════════
# 因子指标 (预测后计算)
# ══════════════════════════════════════════════════════════════

def prediction_factor_metrics(
    *,
    current_price: float,
    predicted_price: float,
    history: PriceHistory | None,
    market_history: PriceHistory | None = None,
    horizon_days: int = 7,
) -> dict[str, float]:
    row = history_to_feature_row(
        MarketQuote(
            market_hash_name=history.market_hash_name if history else "unknown",
            platform="factor",
            sell_price=current_price,
        ),
        history,
        market_history,
    )
    expected_return = predicted_price / max(current_price, 0.01) - 1.0
    market_return = math.exp(row["market_ret_7"]) - 1.0
    alpha_return = expected_return - market_return
    realized_vol = max(row["vol_14"], 0.005) * math.sqrt(horizon_days)
    sharpe = expected_return / realized_vol if realized_vol > 0 else 0.0
    factor_score = (
        alpha_return * 100 + sharpe * 8 - abs(min(row["drawdown_30"], 0.0)) * 35 - row["spread"] * 20
    )
    return {
        "expected_return": expected_return,
        "alpha_return": alpha_return,
        "volatility": realized_vol,
        "sharpe": sharpe,
        "max_drawdown": row["drawdown_30"],
        "factor_score": factor_score,
    }


# ══════════════════════════════════════════════════════════════
# 内部工具
# ══════════════════════════════════════════════════════════════

def _log(s):
    return s.clip(lower=0.01).apply(math.log)

def _clip(s, lo, hi):
    return s.clip(lower=lo, upper=hi)

def _market_features(market_history: PriceHistory | None) -> dict[str, float]:
    prices = [float(p) for p in (market_history.prices if market_history else []) if p and p > 0]
    if len(prices) < 8:
        return {"market_ret_7": 0.0, "market_ret_14": 0.0, "market_ret_30": 0.0,
                "market_vol_7": 0.01, "market_vol_14": 0.015,
                "market_index_drawdown": 0.0}
    returns = [math.log(prices[i] / max(prices[i - 1], 0.01)) for i in range(1, len(prices)) if prices[i - 1] > 0]

    def ret(days): return 0.0 if len(prices) <= days else math.log(prices[-1] / max(prices[-1 - days], 0.01))

    def mvol(days):
        s = returns[-days:] if len(returns) >= days else returns
        return statistics.pstdev(s) if len(s) >= 2 else 0.01

    dd = math.log(prices[-1] / max(prices[-30:])) if len(prices) >= 5 else 0.0
    return {
        "market_ret_7":  _clip_n(ret(7),  -0.35, 0.35),
        "market_ret_14": _clip_n(ret(14), -0.55, 0.55),
        "market_ret_30": _clip_n(ret(30), -0.55, 0.55),
        "market_vol_7":  _clip_n(max(mvol(7), 0.002),  0.002, 0.25),
        "market_vol_14": _clip_n(max(mvol(14), 0.005), 0.005, 0.20),
        "market_index_drawdown": _clip_n(dd, -0.5, 0.1),
    }

def _clip_n(v, lo, hi):
    return min(max(v, lo), hi)

def _base_name(market_hash_name: str) -> str:
    """提取基础名称 (去掉磨损和StatTrak前缀)"""
    import re
    s = re.sub(r"^StatTrak™\s+", "", market_hash_name)
    s = re.sub(r"^Souvenir\s+", "", s)
    s = re.sub(r"\s+\(.*\)$", "", s)
    return s

def _extract_collection(market_hash_name: str) -> str:
    """从市场名尝试推断收藏品 — 简单启发式"""
    return ""  # 实际由评估器从 catalog 提供


def _norm_collection(value: str | None) -> str:
    import re
    text = (value or "").lower()
    return re.sub(r"[\s_\-:：·（）()\[\]]+", "", text)
