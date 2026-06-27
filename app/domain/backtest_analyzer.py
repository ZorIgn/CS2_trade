"""回测分析 + 报告生成 + 可视化

统一使用已保存 LightGBM 模型，输出完整算法交易报告、JSON/HTML 报告、图表。"""

from __future__ import annotations

import base64
import json
import math
import os
import pickle
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

os.environ.setdefault("LOKY_MAX_CPU_COUNT", "2")

from app.config import get_settings
from app.ml.features import FEATURE_COLUMNS
from app.ml.training import build_training_frame

# 可选依赖
try:
    from scipy.stats import spearmanr as _spearmanr
except ImportError:
    _spearmanr = None

# ── matplotlib 非交互后端 ───────────────────────────────────
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker

plt.rcParams["axes.unicode_minus"] = False
# 尝试中文字体，不存在则退回默认
for _font in ["Microsoft YaHei", "SimHei", "DejaVu Sans"]:
    try:
        matplotlib.font_manager.findfont(_font, fallback_to_default=False)
        plt.rcParams["font.sans-serif"] = [_font]
        break
    except Exception:
        continue


ACADEMIC_REFERENCES = [
    {
        "key": "gu_kelly_xiu_2020",
        "title": "Empirical Asset Pricing via Machine Learning",
        "authors": "Gu, Kelly, and Xiu",
        "venue": "Review of Financial Studies, 2020",
        "url": "https://doi.org/10.1093/rfs/hhaa009",
        "used_for": "机器学习横截面收益预测、特征重要性和样本外检验框架",
    },
    {
        "key": "bailey_backtest_overfitting_2017",
        "title": "The Probability of Backtest Overfitting",
        "authors": "Bailey, Borwein, Lopez de Prado, and Zhu",
        "venue": "Journal of Computational Finance, 2017",
        "url": "https://doi.org/10.21314/JCF.2016.322",
        "used_for": "强调时间切分、样本外评估、策略指标谨慎解释",
    },
    {
        "key": "cs2_virtual_goods_ai_2025",
        "title": "Artificial intelligence for algorithmic trading digital assets: evidence from the Counter-Strike 2 skin market",
        "authors": "Guede-Fernandez, Wagle, Dias, Giordano, Henriques, Costa, and Azevedo",
        "venue": "Frontiers in Artificial Intelligence, 2025",
        "url": "https://doi.org/10.3389/frai.2025.1702924",
        "used_for": "虚拟饰品市场的非传统金融资产建模动机",
    },
]


# ═══════════════════════════════════════════════════════════════
# 安全计算工具
# ═══════════════════════════════════════════════════════════════

def _safe_float(value, default=0.0):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return default
    if isinstance(value, float) and math.isinf(value):
        return default
    return float(value)


def _clip_returns(returns: np.ndarray, lo: float = -0.95, hi: float = 3.0) -> np.ndarray:
    """单期收益裁剪，防止 cumprod overflow"""
    return np.clip(returns, lo, hi)


def _calc_drawdown(returns: np.ndarray) -> float:
    """对数收益法计算最大回撤，避免 overflow"""
    if len(returns) == 0:
        return 0.0
    r = _clip_returns(returns, lo=-0.5, hi=1.0)
    log_eq = np.log1p(r).cumsum()
    log_eq = np.clip(log_eq, -10.0, 10.0)
    peak = np.maximum.accumulate(log_eq)
    dd = log_eq - peak  # log drawdown, always <= 0
    # 最大对数回撤转百分比
    max_log_dd = float(np.min(dd))
    if max_log_dd >= 0 or math.isnan(max_log_dd):
        return 0.0
    return float(1.0 - np.exp(max_log_dd))


def _calc_sharpe(returns: np.ndarray, rf_annual: float = 0.02, periods_per_year: float = 52.0) -> float:
    if len(returns) < 2:
        return 0.0
    r = _clip_returns(returns)
    excess = np.mean(r) - rf_annual / periods_per_year
    std = np.std(r)
    return float(excess / std * np.sqrt(periods_per_year)) if std > 0 else 0.0


def _calc_sortino(returns: np.ndarray, rf_annual: float = 0.02, periods_per_year: float = 52.0) -> float:
    if len(returns) < 2:
        return 0.0
    r = _clip_returns(returns)
    excess = np.mean(r) - rf_annual / periods_per_year
    down = r[r < 0]
    if len(down) < 2:
        return 0.0
    d_std = np.std(down)
    return float(excess / d_std * np.sqrt(periods_per_year)) if d_std > 0 else 0.0


def _calc_calmar(returns: np.ndarray) -> float:
    if len(returns) < 2:
        return 0.0
    r = _clip_returns(returns)
    ann_ret = float(np.mean(r) * 52)
    dd = _calc_drawdown(r)
    return ann_ret / dd if dd > 0 else 0.0


def _spearman_ic(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Spearman rank correlation"""
    if _spearmanr is None:
        return 0.0
    corr, _ = _spearmanr(y_true, y_pred)
    return _safe_float(corr)


# ═══════════════════════════════════════════════════════════════
# 完整回测报告
# ═══════════════════════════════════════════════════════════════

@dataclass
class FullBacktestReport:
    status: str = "success"
    # 基本信息
    mode: str = ""
    model_available: bool = False
    platform: str = "buff"
    prediction_days: int = 7
    raw_history_rows: int = 0
    raw_history_symbols: int = 0
    feature_rows: int = 0
    feature_symbols: int = 0
    train_rows: int = 0
    test_rows: int = 0
    symbols: int = 0
    train_start: str = ""
    train_end: str = ""
    test_start: str = ""
    test_end: str = ""
    # 误差
    mae: float = 0.0
    rmse: float = 0.0
    # 方向
    direction_accuracy: float = 0.0
    alpha_direction: float = 0.0
    # IC
    spearman_ic: float = 0.0
    ic_mean: float = 0.0
    ic_std: float = 0.0
    icir: float = 0.0
    # 分位覆盖
    interval_90_coverage: float = 0.0
    p05_calibration: float = 0.0
    p50_calibration: float = 0.0
    p95_calibration: float = 0.0
    # Top-K
    top10_hit_rate: float = 0.0
    top10_avg_return: float = 0.0
    top20_hit_rate: float = 0.0
    top20_avg_return: float = 0.0
    # 策略
    long_only_avg_return: float = 0.0
    long_short_avg_return: float = 0.0
    trade_rate: float = 0.0
    strategy_sharpe: float = 0.0
    strategy_sortino: float = 0.0
    strategy_max_dd: float = 0.0
    strategy_calmar: float = 0.0
    # 分组
    by_rarity: dict = field(default_factory=dict)
    by_collection: dict = field(default_factory=dict)
    by_liquidity_bucket: dict = field(default_factory=dict)
    # 特征重要性
    feature_importance: dict = field(default_factory=dict)
    # 图表 base64
    charts: dict = field(default_factory=dict)
    # 原始数据(用于前端)
    predictions: list[dict] = field(default_factory=list)
    ic_series: list[dict] = field(default_factory=list)
    methodology: dict = field(default_factory=dict)
    paper_ready: dict = field(default_factory=dict)
    references: list[dict] = field(default_factory=list)
    limitations: list[str] = field(default_factory=list)


class BacktestAnalyzer:
    def __init__(self, db_path: str | None = None):
        self.db_path = db_path or get_settings().sqlite_db_path

    # ── 主方法 ─────────────────────────────────────────────

    def run_full_backtest(
        self,
        *,
        platform: str = "buff",
        prediction_days: int = 7,
        min_samples: int = 80,
        test_fraction: float = 0.25,
        output_dir: str | None = None,
    ) -> FullBacktestReport:
        """执行完整回测分析并生成所有报告和图表"""
        from lightgbm import LGBMRegressor

        settings = get_settings()
        model_path = settings.t7_model_path
        out_dir = Path(output_dir or Path(settings.sqlite_db_path).parent)
        out_dir.mkdir(parents=True, exist_ok=True)
        charts_dir = out_dir / "charts"
        charts_dir.mkdir(parents=True, exist_ok=True)

        bundle = _load_model_bundle(model_path)
        model_available = bundle is not None
        report = FullBacktestReport(mode="time_split_holdout",
                                    model_available=model_available,
                                    platform=platform, prediction_days=prediction_days)
        raw_stats = _raw_history_stats(self.db_path, platform)
        report.raw_history_rows = raw_stats["rows"]
        report.raw_history_symbols = raw_stats["symbols"]

        # 1. 构建数据
        frame = build_training_frame(self.db_path, platform=platform, horizon_days=prediction_days).sort_values("dt")
        report.feature_rows = int(len(frame))
        report.feature_symbols = int(frame["market_hash_name"].nunique()) if not frame.empty else 0
        if len(frame) < min_samples:
            report.status = "insufficient_data"
            report.methodology = _build_methodology_summary(report)
            report.paper_ready = _build_paper_ready_results(report)
            report.references = ACADEMIC_REFERENCES
            report.limitations = _build_limitations(report)
            return report

        split = int(len(frame) * (1 - test_fraction))
        split = max(20, min(split, len(frame) - 20))
        train = frame.iloc[:split].copy()
        test = frame.iloc[split:].copy()

        report.train_rows = len(train)
        report.test_rows = len(test)
        report.symbols = report.feature_symbols
        report.train_start, report.train_end = str(train["dt"].min()), str(train["dt"].max())
        report.test_start, report.test_end = str(test["dt"].min()), str(test["dt"].max())

        x_train, y_train = train[FEATURE_COLUMNS], train["target"]
        x_test, y_test = test[FEATURE_COLUMNS], test["target"]

        # 2. 获取预测
        # Backtest metrics must be out-of-sample.  The saved full-sample model is
        # still reported as available for deployment, but the holdout report
        # trains only on the chronological train segment and predicts the latest
        # holdout segment.
        params = {"n_estimators": 240, "learning_rate": 0.035, "num_leaves": 31,
                  "min_child_samples": 10, "subsample": 0.9, "colsample_bytree": 0.9,
                  "random_state": 42, "verbose": -1}
        m_p05 = LGBMRegressor(objective="quantile", alpha=0.05, **params); m_p05.fit(x_train, y_train)
        m_p50 = LGBMRegressor(objective="quantile", alpha=0.50, **params); m_p50.fit(x_train, y_train)
        m_p95 = LGBMRegressor(objective="quantile", alpha=0.95, **params); m_p95.fit(x_train, y_train)
        p05, p50, p95 = m_p05.predict(x_test), m_p50.predict(x_test), m_p95.predict(x_test)
        fi = {col: float(imp) for col, imp in zip(FEATURE_COLUMNS, m_p50.feature_importances_)}
        report.feature_importance = dict(sorted(fi.items(), key=lambda x: -x[1])[:15])

        # 3. 核心指标
        actual_log = y_test.to_numpy()
        actual_ret = np.expm1(actual_log)
        pred_ret = np.expm1(p50)
        market_ret = np.expm1(test["market_ret_7"].to_numpy())

        errors = pred_ret - actual_ret
        report.mae = float(np.mean(np.abs(errors)))
        report.rmse = float(np.sqrt(np.mean(errors ** 2)))

        report.direction_accuracy = float(np.mean(np.sign(actual_ret) == np.sign(pred_ret)))
        report.alpha_direction = float(np.mean(np.sign(actual_ret - market_ret) == np.sign(pred_ret - market_ret)))

        # Spearman IC
        report.spearman_ic = _spearman_ic(actual_ret, pred_ret)

        # IC 时序
        ic_series_data = _compute_ic_series(test, actual_ret, pred_ret)
        ic_values = [v for _, v in ic_series_data]
        report.ic_mean = float(np.mean(ic_values)) if ic_values else 0.0
        report.ic_std = float(np.std(ic_values)) if ic_values else 0.0
        report.icir = report.ic_mean / report.ic_std if report.ic_std > 0 else 0.0
        report.ic_series = [{"date": d, "ic": float(v)} for d, v in ic_series_data]

        # 分位覆盖
        lo, hi = np.minimum(p05, p95), np.maximum(p05, p95)
        report.interval_90_coverage = float(np.mean((actual_log >= lo) & (actual_log <= hi)))
        report.p05_calibration = float(np.mean(actual_log < lo))
        report.p50_calibration = float(np.mean(actual_log < p50))
        report.p95_calibration = float(np.mean(actual_log > hi))

        # Top-K
        report.top10_hit_rate, report.top10_avg_return = _top_k(test, actual_ret, pred_ret, k=10)
        report.top20_hit_rate, report.top20_avg_return = _top_k(test, actual_ret, pred_ret, k=20)

        # 策略
        selected = pred_ret > 0
        long_rets = actual_ret[selected] if selected.sum() > 0 else np.array([0.0])
        report.long_only_avg_return = float(np.mean(long_rets))
        report.trade_rate = float(np.mean(selected))
        report.strategy_sharpe = _calc_sharpe(long_rets)
        report.strategy_sortino = _calc_sortino(long_rets)
        report.strategy_max_dd = _calc_drawdown(long_rets)
        report.strategy_calmar = _calc_calmar(long_rets)

        # 多空(仅模拟)
        long_short_rets = actual_ret * np.sign(pred_ret)
        report.long_short_avg_return = float(np.mean(long_short_rets))

        # 分组
        report.by_rarity = _group_by(test, actual_ret, pred_ret, "rarity") if "rarity" in test.columns else {}
        report.by_collection = _group_by(test, actual_ret, pred_ret, "collection") if "collection" in test.columns else {}
        report.by_liquidity_bucket = _group_by_liquidity(test, actual_ret, pred_ret)

        # 生成图表
        report.charts["scatter"] = _chart_scatter(actual_ret, pred_ret, charts_dir)
        report.charts["residual_dist"] = _chart_residual_dist(errors, charts_dir)
        report.charts["quantile_coverage"] = _chart_quantile_coverage(actual_log, p05, p50, p95, charts_dir)
        report.charts["equity_curve"] = _chart_equity_curve(long_rets, charts_dir)
        report.charts["drawdown_curve"] = _chart_drawdown_curve(long_rets, charts_dir)
        report.charts["ic_series_plot"] = _chart_ic_series(ic_values, charts_dir)
        report.charts["feature_importance"] = _chart_feature_importance(report.feature_importance, charts_dir)
        report.charts["collection_heatmap"] = _chart_group_heatmap(report.by_collection, "collection", charts_dir)
        report.charts["rarity_heatmap"] = _chart_group_heatmap(report.by_rarity, "rarity", charts_dir)

        # 预测明细
        report.predictions = _build_predictions_list(test, actual_ret, pred_ret, p05, p95)
        report.methodology = _build_methodology_summary(report)
        report.paper_ready = _build_paper_ready_results(report)
        report.references = ACADEMIC_REFERENCES
        report.limitations = _build_limitations(report)

        # 写报告文件
        _save_reports(report, out_dir)

        return report


# ═══════════════════════════════════════════════════════════════
# 分组分析
# ═══════════════════════════════════════════════════════════════

def _group_by(df: pd.DataFrame, actual: np.ndarray, pred: np.ndarray, col: str) -> dict:
    """按某列分组统计 MAE 和方向命中率"""
    if col not in df.columns:
        return {}
    working = df[[col]].reset_index(drop=True).copy()
    working["_actual"] = actual
    working["_pred"] = pred
    result = {}
    for name, group in working.groupby(col, dropna=False):
        n = len(group)
        if n < 20:
            continue
        a = group["_actual"].to_numpy()
        p = group["_pred"].to_numpy()
        result[str(name)[:40]] = {
            "n": int(n),
            "mae": _safe_float(np.mean(np.abs(p - a))),
            "dir_acc": _safe_float(np.mean(np.sign(a) == np.sign(p))),
            "avg_ret": _safe_float(np.mean(a)),
        }
    return dict(sorted(result.items(), key=lambda x: -x[1]["n"]))


def _group_by_liquidity(df: pd.DataFrame, actual: np.ndarray, pred: np.ndarray) -> dict:
    """按 depth 分桶"""
    depth = df.get("depth", pd.Series([0] * len(df))).to_numpy()
    buckets = {"low": depth < 10, "mid": (depth >= 10) & (depth < 100), "high": depth >= 100}
    result = {}
    for name, mask in buckets.items():
        if mask.sum() < 20:
            continue
        a, p = actual[mask], pred[mask]
        result[name] = {
            "n": int(mask.sum()),
            "mae": _safe_float(np.mean(np.abs(p - a))),
            "dir_acc": _safe_float(np.mean(np.sign(a) == np.sign(p))),
            "avg_ret": _safe_float(np.mean(a)),
        }
    return result


def _top_k(df: pd.DataFrame, actual: np.ndarray, pred: np.ndarray, k: int = 10) -> tuple[float, float]:
    """Top-K 预测：选预测收益最高的 K% 考察实际表现"""
    n = max(int(len(pred) * k / 100), 1)
    top_idx = np.argsort(pred)[-n:]
    hit = float(np.mean(actual[top_idx] > 0))
    avg_ret = float(np.mean(actual[top_idx]))
    return hit, avg_ret


# ═══════════════════════════════════════════════════════════════
# IC 时序
# ═══════════════════════════════════════════════════════════════

def _compute_ic_series(df: pd.DataFrame, actual: np.ndarray, pred: np.ndarray) -> list[tuple]:
    if _spearmanr is None:
        return []
    df = df.copy()
    df["actual"] = actual
    df["pred"] = pred
    ic_list = []
    for dt, group in df.groupby("dt"):
        if len(group) < 10:
            continue
        corr, _ = _spearmanr(group["actual"], group["pred"])
        if not math.isnan(corr):
            ic_list.append((str(dt), float(corr)))
    return ic_list


# ═══════════════════════════════════════════════════════════════
# 图表生成
# ═══════════════════════════════════════════════════════════════

def _save_fig(charts_dir: Path, name: str) -> str:
    path = charts_dir / f"{name}.png"
    plt.tight_layout()
    plt.savefig(path, dpi=100, bbox_inches="tight")
    plt.close()
    # 转为 base64
    with open(path, "rb") as f:
        return base64.b64encode(f.read()).decode()


def _chart_scatter(actual: np.ndarray, pred: np.ndarray, charts_dir: Path) -> str:
    plt.figure(figsize=(7, 5))
    plt.hexbin(actual, np.clip(pred, -0.5, 0.5), gridsize=60, cmap="Blues", mincnt=1)
    plt.colorbar(label="count")
    lim = max(abs(actual).max(), abs(np.clip(pred, -0.5, 0.5)).max(), 0.15)
    plt.plot([-lim, lim], [-lim, lim], "r--", alpha=0.6)
    plt.xlim(-lim, lim); plt.ylim(-lim, lim)
    plt.xlabel("Actual Return"); plt.ylabel("Predicted Return")
    plt.title("Actual vs Predicted T+7 Return")
    return _save_fig(charts_dir, "scatter")


def _chart_residual_dist(errors: np.ndarray, charts_dir: Path) -> str:
    plt.figure(figsize=(7, 4))
    plt.hist(np.clip(errors, -0.3, 0.3), bins=80, color="steelblue", edgecolor="white", alpha=0.85)
    plt.axvline(0, color="red", linestyle="--", alpha=0.6)
    plt.xlabel("Prediction Error (pred - actual)"); plt.ylabel("Count")
    plt.title("Residual Distribution")
    return _save_fig(charts_dir, "residual_dist")


def _chart_quantile_coverage(actual_log, p05, p50, p95, charts_dir: Path) -> str:
    plt.figure(figsize=(8, 5))
    idx = np.argsort(p50)
    n_show = min(300, len(idx))
    step = max(len(idx) // n_show, 1)
    ix = idx[::step]
    plt.fill_between(range(len(ix)), p05[ix], p95[ix], alpha=0.25, color="steelblue", label="P05-P95")
    plt.plot(p50[ix], color="steelblue", lw=0.8, label="P50 predicted")
    plt.plot(actual_log[ix], color="darkorange", lw=0.5, alpha=0.7, label="Actual")
    plt.legend(fontsize=9); plt.title("Quantile Coverage (P05/P50/P95)")
    plt.xlabel("Test sample index (sorted by P50)"); plt.ylabel("Log return")
    return _save_fig(charts_dir, "quantile_coverage")


def _chart_equity_curve(returns: np.ndarray, charts_dir: Path) -> str:
    r = _clip_returns(returns, lo=-0.5, hi=1.0)
    log_eq = np.log1p(r).cumsum()
    # 防溢出：clip log equity range
    log_eq = np.clip(log_eq, -10, 10)
    eq = np.exp(log_eq)
    plt.figure(figsize=(8, 4))
    plt.plot(eq, color="steelblue", lw=0.8)
    plt.axhline(eq[0] if len(eq) > 0 else 1.0, color="gray", linestyle="--", alpha=0.5)
    plt.title("Long-Only Strategy Equity Curve"); plt.ylabel("Equity")
    return _save_fig(charts_dir, "equity_curve")


def _chart_drawdown_curve(returns: np.ndarray, charts_dir: Path) -> str:
    r = _clip_returns(returns, lo=-0.5, hi=1.0)
    log_eq = np.log1p(r).cumsum()
    log_eq = np.clip(log_eq, -10, 10)
    eq = np.exp(log_eq)
    peak = np.maximum.accumulate(eq)
    dd = (eq - peak) / np.where(peak > 0, peak, 1.0)
    dd = np.clip(dd, -1.0, 0.0)
    plt.figure(figsize=(8, 4))
    plt.fill_between(range(len(dd)), 0, dd, color="crimson", alpha=0.5)
    plt.title("Strategy Drawdown Curve"); plt.ylabel("Drawdown")
    plt.ylim(-1.0, 0.05)
    return _save_fig(charts_dir, "drawdown_curve")


def _chart_ic_series(ic_list: list[float], charts_dir: Path) -> str:
    if not ic_list:
        return ""
    plt.figure(figsize=(8, 4))
    plt.plot(ic_list, color="steelblue", lw=0.6)
    plt.axhline(0, color="gray", linestyle="--", alpha=0.5)
    rolling = pd.Series(ic_list).rolling(20, min_periods=5).mean()
    plt.plot(rolling.values, color="darkorange", lw=1.2, label="20-period rolling mean")
    plt.legend(fontsize=9); plt.title("Spearman IC Time Series")
    return _save_fig(charts_dir, "ic_series")


def _chart_feature_importance(fi: dict, charts_dir: Path) -> str:
    if not fi:
        return ""
    names = list(fi.keys())[:15]
    vals = [fi[n] for n in names]
    plt.figure(figsize=(8, 5))
    plt.barh(range(len(names)), vals, color="steelblue")
    plt.yticks(range(len(names)), names, fontsize=8)
    plt.gca().invert_yaxis()
    plt.title("Feature Importance (Top 15)"); plt.xlabel("Importance")
    return _save_fig(charts_dir, "feature_importance")


def _chart_group_heatmap(groups: dict, label: str, charts_dir: Path) -> str:
    if not groups or len(groups) < 2:
        return ""
    items = list(groups.items())[:20]
    names = [k for k, _ in items]
    mae_vals = [v["mae"] for _, v in items]
    dir_vals = [v["dir_acc"] for _, v in items]
    data = np.array([mae_vals, dir_vals])
    fig, ax = plt.subplots(figsize=(max(8, len(names) * 0.35), 4))
    im = ax.imshow(data, aspect="auto", cmap="RdYlGn_r")
    ax.set_xticks(range(len(names)))
    ax.set_xticklabels(names, rotation=45, ha="right", fontsize=7)
    ax.set_yticks([0, 1])
    ax.set_yticklabels(["MAE", "Dir Acc"], fontsize=9)
    plt.colorbar(im, ax=ax)
    plt.title(f"{label} Group Performance")
    return _save_fig(charts_dir, f"heatmap_{label}")


# ═══════════════════════════════════════════════════════════════
# 预测明细 + 报告输出
# ═══════════════════════════════════════════════════════════════

def _build_predictions_list(df: pd.DataFrame, actual_ret, pred_ret, p05, p95) -> list[dict]:
    r = []
    for i in range(min(200, len(df))):
        r.append({
            "dt": str(df.iloc[i]["dt"]),
            "symbol": str(df.iloc[i]["market_hash_name"]),
            "actual_return": _safe_float(actual_ret[i]),
            "predicted_return": _safe_float(pred_ret[i]),
            "p05": _safe_float(np.expm1(p05[i])) if p05 is not None else 0,
            "p95": _safe_float(np.expm1(p95[i])) if p95 is not None else 0,
        })
    return r


def _build_methodology_summary(report: FullBacktestReport) -> dict:
    return {
        "asset_universe": "CS2 trade-up eligible weapon skins and special contract outputs.",
        "label": f"log return over T+{report.prediction_days}: log(price_t+h / price_t)",
        "model": "LightGBM quantile regressors for P05/P50/P95 return intervals.",
        "features": {
            "price": ["log_price", "ret_1", "ret_3", "ret_7", "ret_14", "ret_30", "price_percentile"],
            "liquidity": ["volume_24h", "volume_7d", "depth", "spread", "liquidity_risk_score"],
            "market": ["market_ret_7", "market_ret_14", "market_ret_30", "market_vol_7", "market_vol_14"],
            "alchemy": ["is_popular_material", "is_popular_output", "is_stattrak", "recipe_usage_count"],
            "risk": ["vol_7", "vol_14", "vol_30", "drawdown_30", "price_gap_risk"],
        },
        "data_scope": "Uses all collected rows in price_history_daily for the selected platform before daily aggregation and T+7 label construction; no LIMIT or sampling is applied.",
        "validation": "Chronological holdout split; no random shuffle; metrics are computed on the latest holdout segment using models fitted only on the earlier train segment.",
        "strategy_proxy": "Long-only proxy buys items with positive predicted T+7 return and reports Sharpe, Sortino, drawdown, and Calmar.",
    }


def _build_paper_ready_results(report: FullBacktestReport) -> dict:
    return {
        "sample": {
            "platform": report.platform,
            "prediction_days": report.prediction_days,
            "raw_history_rows": report.raw_history_rows,
            "raw_history_symbols": report.raw_history_symbols,
            "feature_rows": report.feature_rows,
            "feature_symbols": report.feature_symbols,
            "train_rows": report.train_rows,
            "test_rows": report.test_rows,
            "symbols": report.symbols,
            "train_window": [report.train_start, report.train_end],
            "test_window": [report.test_start, report.test_end],
        },
        "prediction": {
            "mae": report.mae,
            "rmse": report.rmse,
            "direction_accuracy": report.direction_accuracy,
            "alpha_direction_accuracy": report.alpha_direction,
            "spearman_ic": report.spearman_ic,
            "ic_mean": report.ic_mean,
            "ic_std": report.ic_std,
            "icir": report.icir,
            "interval_90_coverage": report.interval_90_coverage,
        },
        "ranking_strategy": {
            "top10_hit_rate": report.top10_hit_rate,
            "top10_avg_return": report.top10_avg_return,
            "top20_hit_rate": report.top20_hit_rate,
            "top20_avg_return": report.top20_avg_return,
            "trade_rate": report.trade_rate,
            "long_only_avg_return": report.long_only_avg_return,
            "strategy_sharpe": report.strategy_sharpe,
            "strategy_sortino": report.strategy_sortino,
            "strategy_max_drawdown": report.strategy_max_dd,
            "strategy_calmar": report.strategy_calmar,
        },
        "feature_importance_top10": dict(list(report.feature_importance.items())[:10]),
        "group_tests": {
            "rarity": report.by_rarity,
            "collection": report.by_collection,
            "liquidity_bucket": report.by_liquidity_bucket,
        },
    }


def _build_limitations(report: FullBacktestReport) -> list[str]:
    notes = [
        "CSQAQ/Buff quotes are observed market snapshots rather than executed trades, so the backtest is a signal validation, not a fill-level execution simulation.",
        "The strategy proxy does not model listing queue priority, slippage beyond spread/liquidity features, or inventory constraints.",
        "Classic recipe usage is encoded as a weak prior from known trade-up templates; it should be treated as domain metadata rather than causal evidence.",
    ]
    if report.symbols < 200:
        notes.append("The symbol universe is small; expand the two-year crawl before using cross-sectional conclusions.")
    if report.interval_90_coverage and abs(report.interval_90_coverage - 0.9) > 0.1:
        notes.append("Quantile interval calibration is materially away from the nominal 90% target; report this as model uncertainty.")
    if report.strategy_sharpe > 3:
        notes.append("Very high Sharpe values can indicate selection bias or insufficient out-of-sample breadth; inspect IC series and groups.")
    return notes


def _paper_markdown(report: FullBacktestReport) -> str:
    pr = report.paper_ready
    prediction = pr.get("prediction", {})
    strategy = pr.get("ranking_strategy", {})
    refs = "\n".join(
        f"- {ref['authors']} ({ref['venue']}), {ref['title']}. {ref['url']}"
        for ref in report.references
    )
    limitations = "\n".join(f"- {note}" for note in report.limitations)
    top_features = "\n".join(
        f"- {name}: {value:.4f}" for name, value in list(report.feature_importance.items())[:10]
    )
    return f"""# CS Trade Algorithmic Trading Results

Generated: {datetime.now(timezone.utc).isoformat()}

## Sample

- Platform: {report.platform}
- Horizon: T+{report.prediction_days}
- Raw history rows: {report.raw_history_rows}
- Raw history symbols: {report.raw_history_symbols}
- Feature rows after T+7 label construction: {report.feature_rows}
- Feature symbols: {report.feature_symbols}
- Train rows: {report.train_rows}
- Test rows: {report.test_rows}
- Symbols: {report.symbols}
- Train window: {report.train_start} to {report.train_end}
- Test window: {report.test_start} to {report.test_end}

## Predictive Performance

- MAE: {prediction.get('mae', 0):.4%}
- RMSE: {prediction.get('rmse', 0):.4%}
- Direction accuracy: {prediction.get('direction_accuracy', 0):.2%}
- Alpha direction accuracy: {prediction.get('alpha_direction_accuracy', 0):.2%}
- Spearman IC: {prediction.get('spearman_ic', 0):.4f}
- IC mean / std / ICIR: {prediction.get('ic_mean', 0):.4f} / {prediction.get('ic_std', 0):.4f} / {prediction.get('icir', 0):.4f}
- 90% quantile interval coverage: {prediction.get('interval_90_coverage', 0):.2%}

## Strategy Proxy

- Top10 hit rate: {strategy.get('top10_hit_rate', 0):.2%}
- Top10 average return: {strategy.get('top10_avg_return', 0):.4%}
- Top20 hit rate: {strategy.get('top20_hit_rate', 0):.2%}
- Top20 average return: {strategy.get('top20_avg_return', 0):.4%}
- Trade rate: {strategy.get('trade_rate', 0):.2%}
- Long-only average return: {strategy.get('long_only_avg_return', 0):.4%}
- Sharpe / Sortino / Calmar: {strategy.get('strategy_sharpe', 0):.4f} / {strategy.get('strategy_sortino', 0):.4f} / {strategy.get('strategy_calmar', 0):.4f}
- Max drawdown: {strategy.get('strategy_max_drawdown', 0):.2%}

## Top Feature Importance

{top_features or "- No feature importance available."}

## Methodology

The model uses a chronological holdout design and predicts T+7 log returns with LightGBM quantile regressors. Features are grouped into price momentum, liquidity/depth, market regime, trade-up domain metadata, and risk factors. The strategy proxy ranks items by predicted median return and evaluates a positive-signal long-only portfolio.

## Limitations

{limitations}

## References

{refs}
"""


def _save_reports(report: FullBacktestReport, out_dir: Path):
    """保存 4 个报告文件"""
    # JSON report
    json_data = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": report.status, "mode": report.mode,
        "model_available": report.model_available,
        "platform": report.platform, "prediction_days": report.prediction_days,
        "raw_history": {"rows": report.raw_history_rows, "symbols": report.raw_history_symbols},
        "feature_frame": {"rows": report.feature_rows, "symbols": report.feature_symbols},
        "train": {"rows": report.train_rows, "start": report.train_start, "end": report.train_end},
        "test": {"rows": report.test_rows, "start": report.test_start, "end": report.test_end},
        "symbols": report.symbols,
        "errors": {"mae": report.mae, "rmse": report.rmse},
        "direction": {"accuracy": report.direction_accuracy, "alpha_accuracy": report.alpha_direction},
        "ic": {"spearman": report.spearman_ic, "mean": report.ic_mean, "std": report.ic_std, "icir": report.icir},
        "quantile": {"interval_90": report.interval_90_coverage, "p05_cal": report.p05_calibration,
                     "p50_cal": report.p50_calibration, "p95_cal": report.p95_calibration},
        "top_k": {"top10_hit": report.top10_hit_rate, "top10_avg": report.top10_avg_return,
                  "top20_hit": report.top20_hit_rate, "top20_avg": report.top20_avg_return},
        "strategy": {"long_only_avg": report.long_only_avg_return, "long_short_avg": report.long_short_avg_return,
                     "trade_rate": report.trade_rate, "sharpe": report.strategy_sharpe,
                     "sortino": report.strategy_sortino, "max_drawdown": report.strategy_max_dd,
                     "calmar": report.strategy_calmar},
        "groups": {"rarity": report.by_rarity, "collection": report.by_collection,
                   "liquidity_bucket": report.by_liquidity_bucket},
        "feature_importance": report.feature_importance,
        "predictions": report.predictions[:100],
        "ic_series": report.ic_series[:50],
        "methodology": report.methodology,
        "paper_ready": report.paper_ready,
        "references": report.references,
        "limitations": report.limitations,
    }
    (out_dir / "backtest_report.json").write_text(json.dumps(json_data, ensure_ascii=False, indent=2), encoding="utf-8")

    (out_dir / "model_report.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "feature_importance": report.feature_importance,
        "metrics": {"mae": report.mae, "rmse": report.rmse,
                    "direction_accuracy": report.direction_accuracy,
                    "spearman_ic": report.spearman_ic, "icir": report.icir},
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    # Pipeline summary
    (out_dir / "pipeline_report.json").write_text(json.dumps({
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "raw_history_rows": report.raw_history_rows,
        "raw_history_symbols": report.raw_history_symbols,
        "feature_rows": report.feature_rows,
        "feature_symbols": report.feature_symbols,
        "train_rows": report.train_rows, "test_rows": report.test_rows,
        "symbols": report.symbols,
        "mae": report.mae, "direction_accuracy": report.direction_accuracy,
        "sharpe": report.strategy_sharpe, "max_dd": report.strategy_max_dd,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    # HTML report
    _html_report(report, out_dir)
    (out_dir / "paper_results.md").write_text(_paper_markdown(report), encoding="utf-8")


def _html_report(report: FullBacktestReport, out_dir: Path):
    charts = report.charts
    html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>CS Trade 模型回测报告</title>
<style>
body {{ font-family: 'Microsoft YaHei', 'Segoe UI', sans-serif; max-width:1100px; margin:0 auto; padding:20px; background:#f5f7fa; color:#1a1a2e; }}
h1 {{ text-align:center; color:#16213e; }} h2 {{ color:#0f3460; border-bottom:2px solid #0f3460; padding-bottom:6px; }}
.kpi-grid {{ display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin:20px 0; }}
.kpi {{ background:white; border-radius:10px; padding:16px; box-shadow:0 2px 8px rgba(0,0,0,0.06); text-align:center; }}
.kpi-val {{ font-size:26px; font-weight:700; }} .kpi-label {{ font-size:12px; color:#888; }}
.kpi-val.good {{ color:#0f7b4e; }} .kpi-val.warn {{ color:#e67e22; }} .kpi-val.bad {{ color:#c0392b; }}
.chart {{ margin:24px 0; text-align:center; }}
.chart img {{ max-width:100%; border-radius:8px; box-shadow:0 2px 12px rgba(0,0,0,0.08); }}
table {{ width:100%; border-collapse:collapse; background:white; border-radius:8px; overflow:hidden; }}
th {{ background:#16213e; color:white; padding:10px; font-size:13px; }}
td {{ padding:8px; border-bottom:1px solid #eee; font-size:13px; text-align:center; }}
.section {{ margin:32px 0; }}
</style></head><body>
<h1>CS Trade 模型回测报告</h1>
<p style="text-align:center;color:#888;">生成时间: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} · 模型: {report.mode} · 测试样本: {report.test_rows} · 饰品: {report.symbols}</p>

<div class="kpi-grid">
{_kpi_card("MAE", f"{report.mae:.2%}", "good" if report.mae < 0.08 else "warn")}
{_kpi_card("RMSE", f"{report.rmse:.2%}", "good" if report.rmse < 0.12 else "warn")}
{_kpi_card("方向命中率", f"{report.direction_accuracy:.1%}", "good" if report.direction_accuracy > 0.55 else "warn")}
{_kpi_card("Spearman IC", f"{report.spearman_ic:.3f}", "good" if report.spearman_ic > 0.03 else "warn")}
{_kpi_card("ICIR", f"{report.icir:.2f}", "good" if report.icir > 0.5 else "warn")}
{_kpi_card("90%覆盖率", f"{report.interval_90_coverage:.1%}", "good" if abs(report.interval_90_coverage - 0.9) < 0.05 else "warn")}
{_kpi_card("Top10命中率", f"{report.top10_hit_rate:.1%}", "good" if report.top10_hit_rate > 0.55 else "warn")}
{_kpi_card("Top20命中率", f"{report.top20_hit_rate:.1%}", "good" if report.top20_hit_rate > 0.55 else "warn")}
{_kpi_card("策略Sharpe", f"{report.strategy_sharpe:.2f}", "good" if report.strategy_sharpe > 1 else "warn")}
{_kpi_card("Sortino", f"{report.strategy_sortino:.2f}", "good" if report.strategy_sortino > 1 else "warn")}
{_kpi_card("最大回撤", f"{report.strategy_max_dd:.1%}", "good" if report.strategy_max_dd < 0.2 else "bad")}
{_kpi_card("Calmar", f"{report.strategy_calmar:.2f}", "good" if report.strategy_calmar > 1 else "warn")}
</div>

<div class="section"><h2>图表</h2>
{"".join(f'<div class="chart"><h3>{name}</h3><img src="data:image/png;base64,{b64}"></div>' for name, b64 in charts.items() if b64)}
</div>

<div class="section"><h2>特征重要性</h2><table><tr><th>特征</th><th>重要性</th></tr>
{"".join(f'<tr><td>{k}</td><td>{v:.4f}</td></tr>' for k, v in report.feature_importance.items())}
</table></div>

<div class="section"><h2>分组表现 (Collection)</h2><table><tr><th>收藏品</th><th>样本数</th><th>MAE</th><th>方向命中率</th></tr>
{"".join(f'<tr><td>{k}</td><td>{v["n"]}</td><td>{v["mae"]:.2%}</td><td>{v["dir_acc"]:.1%}</td></tr>' for k, v in report.by_collection.items())}
</table></div>

</body></html>"""
    (out_dir / "model_report.html").write_text(html, encoding="utf-8")


def _kpi_card(label: str, value: str, cls: str) -> str:
    return f'<div class="kpi"><div class="kpi-val {cls}">{value}</div><div class="kpi-label">{label}</div></div>'


# ═══════════════════════════════════════════════════════════════
# 兼容旧接口
# ═══════════════════════════════════════════════════════════════

class BacktestAnalyzerCompat:
    """兼容旧的 analyze_factor_model_holdout 调用"""
    def __init__(self, db_path=None):
        self._real = BacktestAnalyzer(db_path)

    def analyze_factor_model_holdout(self, **kw) -> dict:
        r = self._real.run_full_backtest(**kw)
        return {
            "status": r.status, "mode": r.mode, "model_available": r.model_available,
            "platform": r.platform, "prediction_days": r.prediction_days,
            "train_rows": r.train_rows, "test_rows": r.test_rows,
            "symbols": r.symbols,
            "avg_actual_return": 0.0, "avg_predicted_return": 0.0,
            "mae_return": r.mae, "direction_accuracy": r.direction_accuracy,
            "alpha_direction_accuracy": r.alpha_direction,
            "interval_90_coverage": r.interval_90_coverage,
            "trade_rate": r.trade_rate,
            "strategy_avg_return": r.long_only_avg_return,
            "strategy_sharpe": r.strategy_sharpe,
            "strategy_max_drawdown": r.strategy_max_dd,
        }

    def analyze_price_prediction_accuracy(self, **kw): return self._real.analyze_price_prediction_accuracy(**kw)
    def analyze_collection_performance(self, **kw): return self._real.analyze_collection_performance(**kw)
    def get_market_sentiment(self, **kw): return self._real.get_market_sentiment(**kw)

    def run_full_backtest(self, **kw): return self._real.run_full_backtest(**kw)


# ── 工具函数（对外） ───────────────────────────────────────────

def _load_model_bundle(path: str) -> dict | None:
    p = Path(path)
    if not p.exists():
        return None
    try:
        with p.open("rb") as f:
            b = pickle.load(f)
        if all(k in b for k in ["models", "feature_columns"]):
            return b
    except Exception:
        pass
    return None


def _raw_history_stats(db_path: str, platform: str) -> dict[str, int]:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT COUNT(*) AS rows, COUNT(DISTINCT market_hash_name) AS symbols
            FROM price_history_daily
            WHERE platform = ?
            """,
            (platform,),
        ).fetchone()
    return {"rows": int(row[0] or 0), "symbols": int(row[1] or 0)}
