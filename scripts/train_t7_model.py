from __future__ import annotations

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.ml.training import train_t7_quantile_model


def main() -> None:
    parser = argparse.ArgumentParser(description="Train the T+7 LightGBM quantile model.")
    parser.add_argument("--db-path", default=None)
    parser.add_argument("--model-path", default=None)
    parser.add_argument("--platform", default=None)
    parser.add_argument("--horizon-days", type=int, default=7)
    parser.add_argument("--min-rows", type=int, default=80)
    args = parser.parse_args()

    settings = get_settings()
    summary = train_t7_quantile_model(
        db_path=args.db_path or settings.sqlite_db_path,
        model_path=args.model_path or settings.t7_model_path,
        platform=args.platform or settings.default_platform,
        horizon_days=args.horizon_days,
        min_rows=args.min_rows,
    )
    print(f"model_path={summary.model_path}")
    print(f"raw_history_rows={summary.raw_history_rows}")
    print(f"raw_history_symbols={summary.raw_history_symbols}")
    print(f"feature_rows={summary.feature_rows}")
    print(f"feature_symbols={summary.feature_symbols}")
    print(f"dropped_rows={summary.dropped_rows}")
    print(f"train_window={summary.train_start} -> {summary.train_end}")


if __name__ == "__main__":
    main()
