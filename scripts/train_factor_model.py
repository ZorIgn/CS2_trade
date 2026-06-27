"""因子模型训练脚本 - 基于本地历史数据训练 T+7 分位数预测模型

生成的模型文件兼容 LightGBMT7Predictor 和 BacktestAnalyzer。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.ml.features import FEATURE_COLUMNS
from app.ml.lightgbm_predictor import save_lightgbm_bundle
from app.ml.training import build_training_frame


def train_model(
    *,
    db_path: str,
    model_path: str,
    platform: str = "buff",
    horizon_days: int = 7,
    min_rows: int = 80,
    report_dir: str | None = None,
) -> dict:
    """训练 T+7 LightGBM 分位数回归模型并保存。"""
    from lightgbm import LGBMRegressor

    print("=" * 60)
    print("CS Trade T+7 因子模型训练")
    print("=" * 60)

    # 1. 构建训练数据
    print(f"\n[1/4] 从数据库构建训练数据...")
    print(f"  数据库: {db_path}")
    print(f"  平台: {platform}")
    print(f"  预测天数: {horizon_days}")

    frame = build_training_frame(db_path, platform=platform, horizon_days=horizon_days)

    print(f"  总样本数: {len(frame)}")
    if frame.empty or len(frame) < min_rows:
        raise RuntimeError(
            f"训练数据不足 ({len(frame)} < {min_rows})，"
            f"请先运行 python scripts/batch_collect_historical.py"
        )

    symbols = int(frame["market_hash_name"].nunique())
    print(f"  覆盖饰品数: {symbols}")

    # 2. 按时间分割训练/测试集
    print(f"\n[2/4] 分割训练集/测试集...")
    train = frame.sort_values("dt")
    split = int(len(train) * 0.75)
    split = max(min_rows, min(split, len(train) - 20))

    train_part = train.iloc[:split]
    test_part = train.iloc[split:]

    x_train = train_part[FEATURE_COLUMNS]
    y_train = train_part["target"]
    x_test = test_part[FEATURE_COLUMNS]
    y_test = test_part["target"]

    print(f"  训练集: {len(x_train)} 样本")
    print(f"  测试集: {len(x_test)} 样本")
    print(f"  特征数: {len(FEATURE_COLUMNS)}")

    # 3. 训练模型
    print(f"\n[3/4] 训练 LightGBM 分位数模型...")
    params = {
        "n_estimators": 240,
        "learning_rate": 0.035,
        "num_leaves": 31,
        "min_child_samples": 10,
        "subsample": 0.9,
        "colsample_bytree": 0.9,
        "random_state": 42,
        "verbose": -1,
    }

    models = {
        "p05": LGBMRegressor(objective="quantile", alpha=0.05, **params),
        "p50": LGBMRegressor(objective="quantile", alpha=0.50, **params),
        "p95": LGBMRegressor(objective="quantile", alpha=0.95, **params),
    }
    for name, model in models.items():
        print(f"  训练 {name} 分位数模型...")
        model.fit(x_train, y_train)

    # 4. 评估 + 保存
    print(f"\n[4/4] 评估并保存模型...")
    import numpy as np

    results = {}
    for name, model in models.items():
        pred = model.predict(x_test)
        mae = float(np.mean(np.abs(pred - y_test)))
        results[name] = {"mae": mae}
        print(f"  {name} MAE: {mae:.4f}")

    # 计算覆盖率
    p05 = models["p05"].predict(x_test)
    p95 = models["p95"].predict(x_test)
    coverage_90 = float(np.mean((y_test >= np.minimum(p05, p95)) & (y_test <= np.maximum(p05, p95))))
    print(f"  90% 区间覆盖率: {coverage_90:.2%}")

    # 方向准确率
    actual_dir = np.sign(y_test)
    pred_dir = np.sign(models["p50"].predict(x_test))
    direction_acc = float(np.mean(actual_dir == pred_dir))
    print(f"  方向命中率: {direction_acc:.2%}")

    # 使用标准格式保存
    confidence = min(0.95, 0.45 + len(frame) / 5000)
    save_lightgbm_bundle(model_path, models, confidence=confidence)
    print(f"  ✓ 模型已保存: {model_path}")

    # 保存训练报告
    training_report = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "platform": platform,
        "horizon_days": horizon_days,
        "samples": int(len(frame)),
        "train_samples": int(len(x_train)),
        "test_samples": int(len(x_test)),
        "symbols": symbols,
        "features": int(len(FEATURE_COLUMNS)),
        "feature_columns": FEATURE_COLUMNS,
        "confidence": confidence,
        "metrics": {
            **results,
            "coverage_90_pct": coverage_90,
            "direction_accuracy": direction_acc,
        },
    }

    report_path = report_dir or str(Path(model_path).with_suffix(".report.json"))
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(training_report, f, ensure_ascii=False, indent=2)
    print(f"  ✓ 训练报告: {report_path}")

    print("\n" + "=" * 60)
    print("训练完成！模型已可被 LightGBMT7Predictor 加载。")
    print("=" * 60)

    return training_report


def main() -> None:
    parser = argparse.ArgumentParser(description="训练 T+7 LightGBM 分位数因子模型")
    parser.add_argument("--platform", default="buff")
    parser.add_argument("--horizon-days", type=int, default=7)
    parser.add_argument("--min-rows", type=int, default=80)
    parser.add_argument("--db-path", default=None)
    parser.add_argument("--model-path", default=None)
    args = parser.parse_args()

    settings = get_settings()

    train_model(
        db_path=args.db_path or settings.sqlite_db_path,
        model_path=args.model_path or settings.t7_model_path,
        platform=args.platform,
        horizon_days=args.horizon_days,
        min_rows=args.min_rows,
    )


if __name__ == "__main__":
    main()
