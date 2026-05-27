from __future__ import annotations

import argparse
import asyncio
from dataclasses import replace
from getpass import getpass
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.services.csqaq_sync import CSQAQSyncService


async def main() -> None:
    parser = argparse.ArgumentParser(description="Sync CSQAQ data into the local SQLite cache.")
    parser.add_argument("--api-key", default=None, help="CSQAQ ApiToken. Prefer --ask-api-key for local use.")
    parser.add_argument("--ask-api-key", action="store_true", help="Prompt for CSQAQ ApiToken without echoing it.")
    parser.add_argument("--whitelist-ip", default=None, help="IP shown or configured in CSQAQ whitelist.")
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
    api_key = getpass("CSQAQ ApiToken: ") if args.ask_api_key else args.api_key
    if api_key or args.whitelist_ip:
        settings = replace(
            settings,
            csqaq_api_token=api_key or settings.csqaq_api_token,
            csqaq_whitelist_ip=args.whitelist_ip or settings.csqaq_whitelist_ip,
        )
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
