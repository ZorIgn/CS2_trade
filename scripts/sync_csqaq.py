from __future__ import annotations

import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings
from app.integrations.csqaq import CSQAQClientError
from app.services.csqaq_sync import CSQAQSyncService


async def main() -> None:
    parser = argparse.ArgumentParser(
        description="Sync CSQAQ data into the local SQLite cache using configured CSQAQ_API_TOKEN."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    containers = sub.add_parser("containers")
    containers.add_argument("--container-limit", type=int, default=5)
    containers.add_argument("--detail-limit", type=int, default=80)
    containers.add_argument("--platform", default=None)
    containers.add_argument("--skip-bind", action="store_true")

    one = sub.add_parser("container")
    one.add_argument("container_id", type=int)
    one.add_argument("--detail-limit", type=int, default=None)
    one.add_argument("--platform", default=None)
    one.add_argument("--skip-bind", action="store_true")

    templates = sub.add_parser("templates")
    templates.add_argument("--page-index", type=int, default=1)
    templates.add_argument("--page-size", type=int, default=500)
    templates.add_argument("--platform", default=None)
    templates.add_argument("--skip-bind", action="store_true")

    histories = sub.add_parser("histories")
    histories.add_argument("--limit", type=int, default=50)
    histories.add_argument("--period", default="90")
    histories.add_argument("--platform", default=None)
    histories.add_argument("--skip-bind", action="store_true")

    prices = sub.add_parser("prices")
    prices.add_argument("--limit", type=int, default=500)
    prices.add_argument("--platform", default=None)
    prices.add_argument("--skip-bind", action="store_true")

    good_index = sub.add_parser("good-index")
    good_index.add_argument("--skip-bind", action="store_true")

    good_search = sub.add_parser("good-search")
    good_search.add_argument("query")
    good_search.add_argument("--page-index", type=int, default=1)
    good_search.add_argument("--page-size", type=int, default=50)
    good_search.add_argument("--skip-bind", action="store_true")

    container_index = sub.add_parser("container-index")
    container_index.add_argument("--skip-bind", action="store_true")

    container_items = sub.add_parser("container-items")
    container_items.add_argument("container_id", type=int)
    container_items.add_argument("--skip-bind", action="store_true")

    sub.add_parser("bind-ip")

    args = parser.parse_args()
    service = CSQAQSyncService(get_settings())

    if args.command == "containers":
        summary = await service.sync_containers(
            platform=args.platform,
            container_limit=args.container_limit,
            detail_limit=args.detail_limit,
            bind_ip_first=not args.skip_bind,
        )
        print(summary)
    elif args.command == "container":
        summary = await service.sync_container(
            args.container_id,
            platform=args.platform,
            detail_limit=args.detail_limit,
            bind_ip_first=not args.skip_bind,
        )
        print(summary)
    elif args.command == "templates":
        summary = await service.sync_goods_template(
            page_index=args.page_index,
            page_size=args.page_size,
            platform=args.platform,
            bind_ip_first=not args.skip_bind,
        )
        print(summary)
    elif args.command == "histories":
        saved = await service.sync_histories(
            platform=args.platform,
            limit=args.limit,
            period=args.period,
            bind_ip_first=not args.skip_bind,
        )
        print(f"history_rows={saved}")
    elif args.command == "prices":
        saved = await service.refresh_cached_prices(
            platform=args.platform,
            limit=args.limit,
            bind_ip_first=not args.skip_bind,
        )
        print(f"quotes={saved}")
    elif args.command == "good-index":
        summary = await service.sync_good_index(bind_ip_first=not args.skip_bind)
        print(summary)
    elif args.command == "good-search":
        saved = await service.search_good_index(
            args.query,
            page_index=args.page_index,
            page_size=args.page_size,
            bind_ip_first=not args.skip_bind,
        )
        print(f"good_index={saved}")
    elif args.command == "container-index":
        summary = await service.sync_container_index(bind_ip_first=not args.skip_bind)
        print(summary)
    elif args.command == "container-items":
        summary = await service.sync_container_items(
            args.container_id,
            bind_ip_first=not args.skip_bind,
        )
        print(summary)
    elif args.command == "bind-ip":
        print(await service.bind_local_ip())


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except CSQAQClientError as exc:
        raise SystemExit(f"CSQAQ error: {exc.message}") from exc
