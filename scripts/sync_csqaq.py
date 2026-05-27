from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.services.csqaq_sync import CSQAQSyncService


async def main() -> None:
    parser = argparse.ArgumentParser(description="Sync CSQAQ data into the local SQLite cache.")
    sub = parser.add_subparsers(dest="command", required=True)

    containers = sub.add_parser("containers")
    containers.add_argument("--container-limit", type=int, default=5)
    containers.add_argument("--detail-limit", type=int, default=80)
    containers.add_argument("--platform", default=None)

    one = sub.add_parser("container")
    one.add_argument("container_id", type=int)
    one.add_argument("--detail-limit", type=int, default=None)
    one.add_argument("--platform", default=None)

    histories = sub.add_parser("histories")
    histories.add_argument("--limit", type=int, default=50)
    histories.add_argument("--period", default="90")
    histories.add_argument("--platform", default=None)

    sub.add_parser("bind-ip")

    args = parser.parse_args()
    settings = get_settings()
    service = CSQAQSyncService(settings)

    if args.command == "containers":
        summary = await service.sync_containers(
            platform=args.platform,
            container_limit=args.container_limit,
            detail_limit=args.detail_limit,
        )
        print(summary)
    elif args.command == "container":
        summary = await service.sync_container(
            args.container_id,
            platform=args.platform,
            detail_limit=args.detail_limit,
        )
        print(summary)
    elif args.command == "histories":
        saved = await service.sync_histories(
            platform=args.platform,
            limit=args.limit,
            period=args.period,
        )
        print(f"history_rows={saved}")
    elif args.command == "bind-ip":
        data = await service.client.bind_local_ip()
        print(data)


if __name__ == "__main__":
    asyncio.run(main())
