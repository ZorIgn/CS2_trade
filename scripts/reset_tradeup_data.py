"""Reset locally cached trade-up market data and generated model reports."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.storage.sqlite_store import SQLiteStore


REPORT_FILES = [
    "backtest_report.json",
    "model_report.json",
    "pipeline_report.json",
    "collection_report.json",
    "model_report.html",
    "paper_results.md",
]


def main() -> None:
    parser = argparse.ArgumentParser(description="清理本地可炼金数据缓存与旧训练报告")
    parser.add_argument("--yes", action="store_true", help="确认执行清理")
    parser.add_argument("--keep-reports", action="store_true", help="只清数据库，不删旧报告")
    parser.add_argument("--keep-model", action="store_true", help="保留旧模型文件")
    args = parser.parse_args()

    if not args.yes:
        raise SystemExit("Refusing to reset without --yes.")

    settings = get_settings()
    store = SQLiteStore(settings.sqlite_db_path)
    deleted = store.clear_tradeup_data()

    storage_dir = Path(settings.sqlite_db_path).parent
    removed: list[str] = []
    if not args.keep_reports:
        for name in REPORT_FILES:
            path = storage_dir / name
            if path.exists():
                path.unlink()
                removed.append(str(path))
        charts = storage_dir / "charts"
        if charts.exists():
            shutil.rmtree(charts)
            removed.append(str(charts))
    if not args.keep_model:
        model_path = Path(settings.t7_model_path)
        if model_path.exists():
            model_path.unlink()
            removed.append(str(model_path))

    print("数据库表已清理:")
    for table, count in deleted.items():
        print(f"  {table}: {count}")
    if removed:
        print("旧报告已删除:")
        for path in removed:
            print(f"  {path}")


if __name__ == "__main__":
    main()
