"""数据诊断脚本 - 检查数据质量和模型状态"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.storage.sqlite_store import SQLiteStore


def diagnose_database(db_path: str, platform: str = "buff") -> dict:
    """诊断数据库状态"""
    print("=" * 60)
    print("数据库状态诊断")
    print("=" * 60)

    store = SQLiteStore(db_path)

    # 检查数据库文件
    db_file = Path(db_path)
    if not db_file.exists():
        print(f"❌ 数据库文件不存在: {db_path}")
        return {"status": "no_database"}

    print(f"✓ 数据库文件: {db_path}")
    print(f"  文件大小: {db_file.stat().st_size / 1024 / 1024:.2f} MB")

    # 检查各个表
    print(f"\n表结构:")

    with store.connect() as conn:
        tables = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()

        for table in tables:
            table_name = table[0]
            count = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
            print(f"  {table_name}: {count} 行")

    # 检查历史数据
    history_rows = store.count_history_rows(platform)
    print(f"\n历史数据:")
    print(f"  总行数: {history_rows}")

    if history_rows > 0:
        # 获取历史数据统计
        with store.connect() as conn:
            stats = conn.execute(f"""
                SELECT
                    COUNT(DISTINCT market_hash_name) as symbols,
                    MIN(ts) as start_ts,
                    MAX(ts) as end_ts
                FROM price_history_daily
                WHERE platform = ?
            """, (platform,)).fetchone()

            if stats:
                symbols = stats[0]
                start_date = datetime.fromtimestamp(stats[1] / 1000, tz=timezone.utc)
                end_date = datetime.fromtimestamp(stats[2] / 1000, tz=timezone.utc)
                days_span = (end_date - start_date).days

                print(f"  饰品数量: {symbols}")
                print(f"  时间范围: {start_date.date()} ~ {end_date.date()}")
                print(f"  跨度: {days_span} 天")

                # 计算平均每个饰品的数据点
                avg_points = history_rows / symbols if symbols > 0 else 0
                print(f"  平均数据点: {avg_points:.1f}")

    # 检查当前报价
    quotes = store.load_latest_quotes(platform)
    print(f"\n当前报价:")
    print(f"  数量: {len(quotes)}")

    if quotes:
        prices = [q.sell_price for q in quotes.values()]
        print(f"  价格范围: {min(prices):.2f} ~ {max(prices):.2f}")
        print(f"  平均价格: {sum(prices) / len(prices):.2f}")

    # 检查饰品目录
    catalog = store.load_catalog()
    print(f"\n饰品目录:")
    print(f"  饰品模板: {len(catalog.skins)}")
    print(f"  收藏品数量: {len(catalog.collections())}")

    # 数据质量评估
    print(f"\n数据质量评估:")

    quality_score = 0
    issues = []

    if history_rows >= 500:
        quality_score += 30
        print(f"  ✓ 历史数据充足 ({history_rows} >= 500)")
    elif history_rows >= 80:
        quality_score += 20
        print(f"  ⚠ 历史数据可用 ({history_rows} >= 80)")
    else:
        issues.append(f"❌ 历史数据不足 ({history_rows} < 80)")

    if len(catalog.skins) >= 200:
        quality_score += 20
        print(f"  ✓ 饰品目录完整 ({len(catalog.skins)} >= 200)")
    elif len(catalog.skins) >= 50:
        quality_score += 10
        print(f"  ⚠ 饰品目录基本可用 ({len(catalog.skins)} >= 50)")
    else:
        issues.append(f"❌ 饰品目录不足 ({len(catalog.skins)} < 50)")

    if len(quotes) >= 100:
        quality_score += 20
        print(f"  ✓ 当前报价充足 ({len(quotes)} >= 100)")
    elif len(quotes) >= 20:
        quality_score += 10
        print(f"  ⚠ 当前报价基本可用 ({len(quotes)} >= 20)")
    else:
        issues.append(f"❌ 当前报价不足 ({len(quotes)} < 20)")

    # 检查数据时间跨度
    if history_rows > 0:
        with store.connect() as conn:
            time_range = conn.execute(f"""
                SELECT (MAX(ts) - MIN(ts)) / (1000 * 60 * 60 * 24) as days
                FROM price_history_daily
                WHERE platform = ?
            """, (platform,)).fetchone()[0]

            if time_range >= 90:
                quality_score += 30
                print(f"  ✓ 时间跨度充足 ({time_range:.0f} 天 >= 90)")
            elif time_range >= 30:
                quality_score += 15
                print(f"  ⚠ 时间跨度基本可用 ({time_range:.0f} 天 >= 30)")
            else:
                issues.append(f"❌ 时间跨度不足 ({time_range:.0f} 天 < 30)")

    print(f"\n数据质量评分: {quality_score}/100")

    if issues:
        print(f"\n发现问题:")
        for issue in issues:
            print(f"  {issue}")

    return {
        "status": "success",
        "history_rows": history_rows,
        "catalog_skins": len(catalog.skins),
        "quotes_count": len(quotes),
        "quality_score": quality_score,
        "issues": issues,
    }


def diagnose_model(model_path: str) -> dict:
    """诊断模型状态"""
    print("\n" + "=" * 60)
    print("模型状态诊断")
    print("=" * 60)

    model_file = Path(model_path)

    if not model_file.exists():
        print(f"❌ 模型文件不存在: {model_path}")
        print("请先运行模型训练脚本")
        return {"status": "no_model"}

    print(f"✓ 模型文件: {model_path}")
    print(f"  文件大小: {model_file.stat().st_size / 1024 / 1024:.2f} MB")

    try:
        import pickle

        with open(model_file, "rb") as f:
            bundle = pickle.load(f)

        # 检查模型结构
        print(f"\n模型信息:")

        if "models" in bundle:
            models = bundle["models"]
            print(f"  模型数量: {len(models)}")
            print(f"  模型类型: {list(models.keys())}")

        if "training_info" in bundle:
            training_info = bundle["training_info"]
            print(f"\n训练信息:")
            print(f"  样本数: {training_info.get('n_samples', 'N/A')}")
            print(f"  特征数: {training_info.get('n_features', 'N/A')}")
            print(f"  饰品数: {training_info.get('n_symbols', 'N/A')}")
            print(f"  置信度: {training_info.get('confidence', 'N/A')}")

            if "trained_at" in training_info:
                trained_at = training_info["trained_at"]
                print(f"  训练时间: {trained_at}")

                # 检查模型是否过期
                trained_date = datetime.fromisoformat(trained_at.replace('Z', '+00:00'))
                days_old = (datetime.now(timezone.utc) - trained_date).days
                print(f"  模型年龄: {days_old} 天")

                if days_old > 30:
                    print(f"  ⚠ 模型可能过期，建议重新训练")

        if "metrics" in bundle:
            metrics = bundle["metrics"]
            print(f"\n模型性能:")
            if "p50" in metrics:
                p50_metrics = metrics["p50"]
                print(f"  P50 MAE: {p50_metrics.get('mae', 'N/A'):.4f}")
                print(f"  P50 RMSE: {p50_metrics.get('rmse', 'N/A'):.4f}")
                print(f"  P50 MAPE: {p50_metrics.get('mape', 'N/A'):.2f}%")

        # 检查模型质量
        quality_score = 0
        issues = []

        if "training_info" in bundle:
            confidence = bundle["training_info"].get("confidence", 0)
            if confidence >= 0.85:
                quality_score += 40
                print(f"\n  ✓ 模型置信度良好 ({confidence:.2f})")
            elif confidence >= 0.70:
                quality_score += 25
                print(f"\n  ⚠ 模型置信度一般 ({confidence:.2f})")
            else:
                issues.append(f"❌ 模型置信度不足 ({confidence:.2f})")

        if "metrics" in bundle and "p50" in bundle["metrics"]:
            mae = bundle["metrics"]["p50"].get("mae", 1.0)
            if mae <= 0.05:
                quality_score += 30
                print(f"  ✓ 模型精度良好 (MAE={mae:.4f})")
            elif mae <= 0.10:
                quality_score += 15
                print(f"  ⚠ 模型精度一般 (MAE={mae:.4f})")
            else:
                issues.append(f"❌ 模型精度不足 (MAE={mae:.4f})")

        print(f"\n模型质量评分: {quality_score}/70")

        if issues:
            print(f"\n发现问题:")
            for issue in issues:
                print(f"  {issue}")

        return {
            "status": "success",
            "quality_score": quality_score,
            "issues": issues,
        }

    except Exception as exc:
        print(f"❌ 模型文件读取失败: {exc}")
        return {"status": "error", "error": str(exc)}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="诊断CS Trade数据质量和模型状态"
    )
    parser.add_argument("--platform", default="buff", help="交易平台")

    args = parser.parse_args()

    settings = get_settings()

    # 诊断数据库
    db_result = diagnose_database(settings.sqlite_db_path, args.platform)

    # 诊断模型
    model_result = diagnose_model(settings.t7_model_path)

    # 总体评估
    print("\n" + "=" * 60)
    print("总体评估")
    print("=" * 60)

    db_quality = db_result.get("quality_score", 0)
    model_quality = model_result.get("quality_score", 0) if model_result.get("status") == "success" else 0

    total_score = db_quality + model_quality
    max_score = 170  # 100 (数据库) + 70 (模型)

    print(f"\n系统健康度: {total_score}/{max_score} ({total_score/max_score*100:.1f}%)")

    if total_score >= 120:
        print(f"✓ 系统状态良好，可以正常使用")
    elif total_score >= 80:
        print(f"⚠ 系统状态一般，建议优化")
    else:
        print(f"❌ 系统状态不佳，需要改进")

    # 推荐操作
    print(f"\n推荐操作:")

    if db_result["history_rows"] < 500:
        print(f"  • 运行批量数据采集: python scripts/batch_collect_historical.py --max-symbols 1000")

    if model_result["status"] == "no_model":
        print(f"  • 训练因子模型: python scripts/train_factor_model.py")
    elif model_result.get("issues"):
        print(f"  • 重新训练模型以提高精度")

    if db_quality >= 80 and model_quality >= 50:
        print(f"  • 启动服务: python -m uvicorn app.main:app --reload")
        print(f"  • 访问界面: http://127.0.0.1:8000")


if __name__ == "__main__":
    main()