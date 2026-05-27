from __future__ import annotations

import asyncio
from dataclasses import dataclass

from app.config import Settings
from app.integrations.csqaq import CSQAQClient
from app.integrations.csqaq_normalizer import (
    history_from_csqaq_chart,
    market_goods_from_csqaq_rows,
    quotes_from_csqaq_price_response,
    quotes_from_good_infos,
    templates_from_csqaq_rows,
)
from app.storage.sqlite_store import SQLiteStore


@dataclass(frozen=True)
class SyncSummary:
    containers: int = 0
    goods_details: int = 0
    templates: int = 0
    market_goods: int = 0
    quotes: int = 0
    history_rows: int = 0


class CSQAQSyncService:
    def __init__(
        self,
        settings: Settings,
        *,
        api_token: str | None = None,
        whitelist_ip: str | None = None,
    ):
        self.settings = settings
        self.whitelist_ip = whitelist_ip or settings.csqaq_whitelist_ip
        self.client = CSQAQClient(api_token or settings.csqaq_api_token, settings.csqaq_base_url)
        self.store = SQLiteStore(settings.sqlite_db_path)

    async def sync_container(
        self,
        container_id: int,
        *,
        platform: str | None = None,
        detail_limit: int | None = None,
    ) -> SyncSummary:
        platform = platform or self.settings.default_platform
        detail_rows = await self.client.get_container_detail(container_id)
        if detail_limit is not None:
            detail_rows = detail_rows[:detail_limit]

        good_infos: list[dict] = []
        for row in detail_rows:
            good_id = row.get("id")
            if good_id is None:
                continue
            detail = await self.client.get_good_detail(good_id)
            goods_info = detail.get("goods_info") if isinstance(detail, dict) else None
            if isinstance(goods_info, dict):
                good_infos.append(goods_info)

        templates = templates_from_csqaq_rows(good_infos)
        market_goods = market_goods_from_csqaq_rows(good_infos)
        quotes = list(quotes_from_good_infos(good_infos, platform=platform).values())

        self.store.save_templates(templates)
        self.store.save_market_goods(market_goods)
        self.store.save_quotes(quotes)
        self.store.record_sync_run(
            "container",
            "ok",
            f"container_id={container_id}, details={len(good_infos)}",
        )
        return SyncSummary(
            containers=1,
            goods_details=len(good_infos),
            templates=len(templates),
            market_goods=len(market_goods),
            quotes=len(quotes),
        )

    async def sync_containers(
        self,
        *,
        platform: str | None = None,
        container_limit: int = 5,
        detail_limit: int | None = 80,
    ) -> SyncSummary:
        containers = await self.client.get_container_list()
        total = SyncSummary(containers=0)
        for row in containers[:container_limit]:
            summary = await self.sync_container(
                int(row["id"]), platform=platform, detail_limit=detail_limit
            )
            total = _merge(total, summary)
        return total

    async def refresh_prices(
        self,
        market_hash_names: list[str],
        *,
        platform: str | None = None,
        batch_size: int = 50,
    ) -> int:
        platform = platform or self.settings.default_platform
        saved = 0
        for start in range(0, len(market_hash_names), batch_size):
            batch = market_hash_names[start : start + batch_size]
            data = await self.client.get_prices_by_market_hash_name(batch)
            quotes = list(quotes_from_csqaq_price_response(data, platform=platform).values())
            saved += self.store.save_quotes(quotes)
        self.store.record_sync_run("prices", "ok", f"saved={saved}")
        return saved

    async def sync_histories(
        self,
        *,
        platform: str | None = None,
        limit: int = 50,
        period: str = "90",
    ) -> int:
        platform = platform or self.settings.default_platform
        rows = self.store.list_market_goods(limit=limit)
        saved = 0
        for row in rows:
            good_id = row.get("source_good_id")
            if good_id is None:
                continue
            chart = await self.client.get_chart(good_id, period=period)
            history = history_from_csqaq_chart(row["market_hash_name"], chart)
            saved += self.store.save_history(history, platform)
        self.store.record_sync_run("histories", "ok", f"saved={saved}")
        return saved


def _merge(left: SyncSummary, right: SyncSummary) -> SyncSummary:
    return SyncSummary(
        containers=left.containers + right.containers,
        goods_details=left.goods_details + right.goods_details,
        templates=left.templates + right.templates,
        market_goods=left.market_goods + right.market_goods,
        quotes=left.quotes + right.quotes,
        history_rows=left.history_rows + right.history_rows,
    )


async def sync_sample(settings: Settings, container_limit: int, detail_limit: int) -> SyncSummary:
    service = CSQAQSyncService(settings)
    return await service.sync_containers(
        container_limit=container_limit,
        detail_limit=detail_limit,
    )
