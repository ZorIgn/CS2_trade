"""端到端流水线 - 采集数据 → 训练模型 → 回测验证 → 评估配方

使用方法:
  python scripts/pipeline.py                    # 完整流水线
  python scripts/pipeline.py --skip-collect      # 跳过采集，直接训练+回测
  python scripts/pipeline.py --train-only        # 仅训练模型
  python scripts/pipeline.py --test-only          # 仅回测已保存的模型
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from datetime import datetime, timezone

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.domain.backtest_analyzer import BacktestAnalyzer
from app.storage.sqlite_store import SQLiteStore


def step_collect(settings, args) -> bool:
    """步骤1：全覆盖数据采集"""
    print("\n" + "=" * 60)
    print("步骤 1/4: 全覆盖数据采集")
    print("=" * 60)

    store = SQLiteStore(settings.sqlite_db_path)
    existing = store.count_history_rows(args.platform)

    if existing >= args.min_rows and not args.force_collect:
        print(f"  ✓ 历史数据已充足 ({existing} 行 >= {args.min_rows})，跳过采集")
        print(f"  使用 --force-collect 强制重新采集")
        return True

    print(f"  当前数据: {existing} 行, 饰品目录: {len(store.load_catalog().skins)}")
    print(f"  启动全覆盖采集 (max={args.max_symbols}, period={args.period})...")

    # 使用全覆盖采集脚本
    try:
        from scripts.collect_full import step_container_index, step_container_detail, step_catalog, step_history, step_prices

        async def run_full():
            from app.integrations.csqaq import CSQAQClient
            client = CSQAQClient(api_token=settings.csqaq_api_token, base_url=settings.csqaq_base_url)
            if args.reset:
                deleted = store.clear_tradeup_data()
                print(f"  ✓ 已清理旧数据: {deleted}")
            await client.ensure_bound(force=True)
            await step_container_index(client, store)
            await step_container_detail(client, store)
            await step_catalog(client, store)
            await step_prices(client, store, args.platform, limit=args.max_symbols)
            await step_history(client, store, args.platform, args.period, limit=args.max_symbols)

        asyncio.run(run_full())
    except (ImportError, Exception) as e:
        print(f"  ✗ 采集失败: {e}")
        return False

    new_rows = store.count_history_rows(args.platform)
    print(f"\n  采集后: 历史 {new_rows} 行, 饰品 {len(store.load_catalog().skins)} 个")
    return new_rows >= args.min_rows


def step_train(settings, args) -> bool:
    """步骤2：训练因子模型"""
    print("\n" + "=" * 60)
    print("步骤 2/4: 训练 T+7 因子模型")
    print("=" * 60)

    from app.ml.training import train_t7_quantile_model

    store = SQLiteStore(settings.sqlite_db_path)
    rows = store.count_history_rows(args.platform)

    if rows < args.min_rows:
        print(f"  ✗ 数据不足: {rows} < {args.min_rows}，无法训练")
        return False

    try:
        summary = train_t7_quantile_model(
            db_path=settings.sqlite_db_path,
            model_path=settings.t7_model_path,
            platform=args.platform,
            horizon_days=7,
            min_rows=args.min_rows,
        )
        print(f"  ✓ 模型已保存: {settings.t7_model_path}")
        print(
            f"  原始历史: {summary.raw_history_rows} 行, "
            f"{summary.raw_history_symbols} 饰品"
        )
        print(
            f"  T+7特征样本: {summary.feature_rows} 行, "
            f"{summary.feature_symbols} 饰品"
        )
        print(f"  训练窗口: {summary.train_start} -> {summary.train_end}")
        print(f"  标签构造丢弃尾部行: {summary.dropped_rows}")
        return True
    except Exception as e:
        print(f"  ✗ 训练失败: {e}")
        return False


def step_backtest(settings, args) -> dict | None:
    """步骤3：历史数据验证模型 — 输出完整报告、图表、HTML"""
    print("\n" + "=" * 60)
    print("步骤 3/4: 历史数据回测验证")
    print("=" * 60)

    analyzer = BacktestAnalyzer(settings.sqlite_db_path)
    report = analyzer.run_full_backtest(
        platform=args.platform,
        prediction_days=7,
        min_samples=max(args.min_rows, 80),
    )

    if report.status != "success":
        print(f"  ✗ 回测失败: {report.status}")
        return None

    print(f"  模式: {report.mode}")
    print(f"  训练/测试样本: {report.train_rows} / {report.test_rows}")
    print(f"  覆盖饰品: {report.symbols}")
    print(f"  MAE: {report.mae:.2%}  RMSE: {report.rmse:.2%}")
    print(f"  方向命中率: {report.direction_accuracy:.2%}")
    print(f"  Spearman IC: {report.spearman_ic:.4f}  ICIR: {report.icir:.2f}")
    print(f"  90% 分位覆盖率: {report.interval_90_coverage:.2%}")
    print(f"  Top10命中率: {report.top10_hit_rate:.2%}  Top20: {report.top20_hit_rate:.2%}")
    print(f"  策略 Sharpe: {report.strategy_sharpe:.2f}  Sortino: {report.strategy_sortino:.2f}")
    print(f"  最大回撤: {report.strategy_max_dd:.2%}  Calmar: {report.strategy_calmar:.2f}")
    print(f"  报告: app/storage/backtest_report.json, model_report.json, model_report.html, paper_results.md")
    print(f"  图表: app/storage/charts/")

    # 质量评估
    if report.direction_accuracy > 0.55 and report.strategy_sharpe > 0.5:
        print(f"\n  ✓ 模型回测通过，可用于生产评估")
    elif report.direction_accuracy > 0.50:
        print(f"\n  ⚠ 模型回测一般，建议增加训练数据")
    else:
        print(f"\n  ✗ 模型回测不达标，需要更多数据或调参")

    return {"status": "ok", "mae": report.mae, "sharpe": report.strategy_sharpe,
            "direction": report.direction_accuracy}


def step_evaluate_sample(settings, args) -> None:
    """步骤4：使用模型评估示例配方"""
    print("\n" + "=" * 60)
    print("步骤 4/4: 示例配方评估")
    print("=" * 60)

    # 检查模型是否可用
    model_path = Path(settings.t7_model_path)
    if not model_path.exists():
        print(f"  ✗ 模型文件不存在: {model_path}")
        print(f"  请先运行训练步骤")
        return

    store = SQLiteStore(settings.sqlite_db_path)
    catalog = store.load_catalog()

    if not catalog.skins:
        print(f"  ✗ 饰品目录为空，请先运行数据采集")
        return

    print(f"  饰品目录: {len(catalog.skins)} 个饰品")
    print(f"  收藏品: {len(catalog.collections())} 个")
    print(f"  模型: {'已加载' if model_path.exists() else '未找到'}")

    # 显示可用的收藏品和配方类型
    collections = catalog.collections()
    if collections:
        print(f"\n  可用收藏品 (前5个):")
        for c in collections[:5]:
            skins = catalog.by_collection(c)
            rarities = set(s.rarity.value for s in skins)
            print(f"    {c}: {len(skins)} 个饰品, 稀有度: {', '.join(rarities)}")

    print(f"\n  系统已就绪！启动前端服务进行实时评估：")
    print(f"    python -m uvicorn app.main:app --reload")
    print(f"    访问: http://127.0.0.1:8000")
    print(f"    在\"炉子评估\"页面输入炼金材料即可查看量化分析结果")


def save_pipeline_report(steps: dict, settings) -> None:
    """保存流水线执行报告"""
    report = {
        "pipeline_completed_at": datetime.now(timezone.utc).isoformat(),
        "steps": steps,
        "config": {
            "platform": settings.default_platform,
            "db_path": settings.sqlite_db_path,
            "model_path": settings.t7_model_path,
        },
    }
    report_path = Path(settings.sqlite_db_path).parent / "pipeline_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"\n流水线报告: {report_path}")


def main():
    parser = argparse.ArgumentParser(description="CS Trade 端到端流水线")
    parser.add_argument("--platform", default="buff")
    parser.add_argument("--period", default="730", help="数据采集历史天数")
    parser.add_argument("--max-symbols", type=int, default=0, help="最大采集饰品数，0表示不截断")
    parser.add_argument("--min-rows", type=int, default=80, help="最小训练样本数")
    parser.add_argument("--skip-collect", action="store_true")
    parser.add_argument("--train-only", action="store_true")
    parser.add_argument("--test-only", action="store_true")
    parser.add_argument("--force-collect", action="store_true")
    parser.add_argument("--reset", action="store_true", help="采集前清理旧可炼金缓存和历史")
    args = parser.parse_args()

    settings = get_settings()
    if not settings.csqaq_api_token:
        print("✗ 未配置 CSQAQ_API_TOKEN，请在 .env.local 中配置")
        sys.exit(1)

    print("=" * 60)
    print("CS Trade 端到端流水线")
    print("=" * 60)
    print(f"平台: {args.platform}")
    print(f"数据库: {settings.sqlite_db_path}")
    print(f"模型路径: {settings.t7_model_path}")
    print(f"最小训练样本: {args.min_rows}")
    print(f"令牌已配置: {bool(settings.csqaq_api_token)}")

    steps = {}

    # 步骤1: 采集
    if not args.test_only:
        if args.skip_collect:
            print("\n[跳过] 数据采集")
            steps["collect"] = "skipped"
        else:
            steps["collect"] = "ok" if step_collect(settings, args) else "failed"

    # 步骤2: 训练
    if not args.test_only and steps.get("collect") != "failed":
        steps["train"] = "ok" if step_train(settings, args) else "failed"
    else:
        steps["train"] = "skipped"

    # 步骤3: 回测
    if not args.train_only:
        backtest_result = step_backtest(settings, args)
        steps["backtest"] = "ok" if backtest_result else "failed"
    else:
        steps["backtest"] = "skipped"

    # 步骤4: 就绪提示
    step_evaluate_sample(settings, args)
    steps["ready"] = "ok"

    save_pipeline_report(steps, settings)

    print("\n" + "=" * 60)
    print("流水线完成！步骤状态:")
    for step, status in steps.items():
        icon = "✓" if status == "ok" else "⚠" if status == "skipped" else "✗"
        print(f"  {icon} {step}: {status}")
    print("=" * 60)


if __name__ == "__main__":
    main()
