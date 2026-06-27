"""Run the academic trading backtest and write paper-ready outputs."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.domain.backtest_analyzer import BacktestAnalyzer
from app.storage.sqlite_store import SQLiteStore


def _pct(value: float) -> str:
    return f"{value:.2%}"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the T+7 factor-model backtest and generate course-paper artifacts."
    )
    parser.add_argument("--platform", default="buff")
    parser.add_argument("--prediction-days", type=int, default=7)
    parser.add_argument("--min-samples", type=int, default=80)
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args()

    settings = get_settings()
    store = SQLiteStore(settings.sqlite_db_path)
    out_dir = Path(args.output_dir or Path(settings.sqlite_db_path).parent)

    print("=" * 60)
    print("CS Trade academic backtest")
    print("=" * 60)
    print(f"Platform: {args.platform}")
    print(f"Database: {settings.sqlite_db_path}")
    print(f"Model: {settings.t7_model_path}")
    print(f"History rows: {store.count_history_rows(args.platform)}")
    print(f"Catalog skins: {len(store.load_catalog().skins)}")

    analyzer = BacktestAnalyzer(settings.sqlite_db_path)
    report = analyzer.run_full_backtest(
        platform=args.platform,
        prediction_days=args.prediction_days,
        min_samples=args.min_samples,
        output_dir=str(out_dir),
    )

    print("\nBacktest status")
    print(f"  Status: {report.status}")
    print(f"  Mode: {report.mode or 'n/a'}")
    print(f"  Model available: {report.model_available}")
    print(f"  Train/test rows: {report.train_rows} / {report.test_rows}")
    print(f"  Symbols: {report.symbols}")

    if report.status == "success":
        print("\nPredictive metrics")
        print(f"  MAE: {_pct(report.mae)}")
        print(f"  RMSE: {_pct(report.rmse)}")
        print(f"  Direction accuracy: {_pct(report.direction_accuracy)}")
        print(f"  Spearman IC: {report.spearman_ic:.4f}")
        print(f"  ICIR: {report.icir:.2f}")
        print(f"  90% interval coverage: {_pct(report.interval_90_coverage)}")

        print("\nStrategy metrics")
        print(f"  Top10 hit rate: {_pct(report.top10_hit_rate)}")
        print(f"  Top20 hit rate: {_pct(report.top20_hit_rate)}")
        print(f"  Sharpe: {report.strategy_sharpe:.2f}")
        print(f"  Sortino: {report.strategy_sortino:.2f}")
        print(f"  Max drawdown: {_pct(report.strategy_max_dd)}")
        print(f"  Calmar: {report.strategy_calmar:.2f}")
    else:
        print(
            f"\nInsufficient data for a full backtest. "
            f"Need at least {args.min_samples} training rows after feature construction."
        )

    title = "Generated artifacts" if report.status == "success" else "Artifact paths after a successful backtest"
    print(f"\n{title}")
    print(f"  {out_dir / 'backtest_report.json'}")
    print(f"  {out_dir / 'model_report.json'}")
    print(f"  {out_dir / 'model_report.html'}")
    print(f"  {out_dir / 'paper_results.md'}")
    print(f"  {out_dir / 'charts'}")
    print("=" * 60)


if __name__ == "__main__":
    main()
