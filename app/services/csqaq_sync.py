from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.config import Settings
from app.integrations.csqaq import CSQAQClient
from app.integrations.csqaq_normalizer import (
    collection_name_for_container,
    container_items_from_csqaq,
    container_rows_from_csqaq,
    good_index_from_csqaq,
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
    container_items: int = 0
    good_index: int = 0
    goods_details: int = 0
    templates: int = 0
    market_goods: int = 0
    quotes: int = 0
    history_rows: int = 0
    bind_message: str | None = None


class CSQAQSyncService:
    def __init__(
        self,
        settings: Settings,
        *,
        client: CSQAQClient | None = None,
        store: SQLiteStore | None = None,
    ):
        self.settings = settings
        self.client = client or CSQAQClient(settings.csqaq_api_token, settings.csqaq_base_url)
        self.store = store or SQLiteStore(settings.sqlite_db_path)

    async def bind_local_ip(self) -> str:
        data = await self.client.bind_local_ip()
        return str(data)

    async def sync_good_index(self, *, bind_ip_first: bool = True) -> SyncSummary:
        bind_message = await self._bind_if_requested(bind_ip_first)
        data = await self.client.get_all_goods_id()
        rows = good_index_from_csqaq(data)
        saved = self.store.save_good_index(rows)
        self.store.record_sync_run("good_index", "ok", f"saved={saved}")
        return SyncSummary(good_index=saved, bind_message=bind_message)

    async def search_good_index(
        self,
        query: str,
        *,
        page_index: int = 1,
        page_size: int = 50,
        bind_ip_first: bool = True,
    ) -> int:
        await self._bind_if_requested(bind_ip_first)
        data = await self.client.get_good_id(
            query,
            page_index=page_index,
            page_size=page_size,
        )
        rows = good_index_from_csqaq(data)
        saved = self.store.save_good_index(rows)
        self.store.record_sync_run("good_index_search", "ok", f"query={query}, saved={saved}")
        return saved

    async def sync_container_index(self, *, bind_ip_first: bool = True) -> SyncSummary:
        bind_message = await self._bind_if_requested(bind_ip_first)
        rows = container_rows_from_csqaq(await self.client.get_container_list())
        saved = self.store.save_containers(rows)
        self.store.record_sync_run("containers_index", "ok", f"saved={saved}")
        return SyncSummary(containers=saved, bind_message=bind_message)

    async def sync_container_items(
        self,
        container_id: int,
        *,
        bind_ip_first: bool = True,
    ) -> SyncSummary:
        bind_message = await self._bind_if_requested(bind_ip_first)
        detail_rows = _extract_list(await self.client.get_container_detail(container_id))
        saved = self.store.save_container_items(
            container_items_from_csqaq(container_id, detail_rows)
        )
        self.store.record_sync_run(
            "container_items",
            "ok",
            f"container_id={container_id}, saved={saved}",
        )
        return SyncSummary(container_items=saved, bind_message=bind_message)

    async def sync_container(
        self,
        container_id: int,
        *,
        platform: str | None = None,
        detail_limit: int | None = None,
        bind_ip_first: bool = True,
        collection_name: str | None = None,
    ) -> SyncSummary:
        platform = platform or self.settings.default_platform
        bind_message = await self._bind_if_requested(bind_ip_first)
        collection = collection_name or await self._resolve_container_name(container_id)
        detail_rows = _extract_list(await self.client.get_container_detail(container_id))
        self.store.save_container_items(container_items_from_csqaq(container_id, detail_rows))
        if detail_limit is not None:
            detail_rows = detail_rows[:detail_limit]

        good_infos: list[dict[str, Any]] = []
        summary = SyncSummary()
        for row in detail_rows:
            if not isinstance(row, dict):
                continue
            good_id = row.get("id")
            if good_id is None:
                continue
            detail = await self.client.get_good_detail(good_id)
            goods_info = detail.get("goods_info") if isinstance(detail, dict) else None
            if isinstance(goods_info, dict):
                goods_info = dict(goods_info)
                goods_info["_sync_collection"] = (
                    collection_name_for_container(goods_info, container_id)
                    or collection
                )
                good_infos.append(goods_info)
                if len(good_infos) >= 20:
                    summary = _merge(summary, self._save_good_infos(good_infos, platform))
                    good_infos = []

        if good_infos:
            summary = _merge(summary, self._save_good_infos(good_infos, platform))
        self.store.record_sync_run(
            "container",
            "ok",
            f"container_id={container_id}, details={summary.goods_details}",
        )
        self.store.mark_container_detail_loaded(container_id)
        return _merge(summary, SyncSummary(containers=1, bind_message=bind_message))

    async def sync_containers(
        self,
        *,
        platform: str | None = None,
        container_limit: int = 5,
        detail_limit: int | None = 80,
        bind_ip_first: bool = True,
    ) -> SyncSummary:
        bind_message = await self._bind_if_requested(bind_ip_first)
        containers = _extract_list(await self.client.get_container_list())
        total = SyncSummary(containers=0, bind_message=bind_message)
        for row in containers[:container_limit]:
            if not isinstance(row, dict) or row.get("id") is None:
                continue
            summary = await self.sync_container(
                int(row["id"]),
                platform=platform,
                detail_limit=detail_limit,
                bind_ip_first=False,
                collection_name=_container_display_name(row),
            )
            total = _merge(total, summary)
        return total

    async def sync_goods_template(
        self,
        *,
        page_index: int = 1,
        page_size: int = 500,
        platform: str | None = None,
        bind_ip_first: bool = True,
    ) -> SyncSummary:
        platform = platform or self.settings.default_platform
        bind_message = await self._bind_if_requested(bind_ip_first)
        data = await self.client.get_goods_template(page_index=page_index, page_size=page_size)
        rows = _extract_list(data)
        summary = self._save_good_infos(rows, platform)
        self.store.record_sync_run(
            "templates",
            "ok",
            f"page_index={page_index}, page_size={page_size}, rows={len(rows)}",
        )
        return _merge(summary, SyncSummary(bind_message=bind_message))

    async def refresh_prices(
        self,
        market_hash_names: list[str],
        *,
        platform: str | None = None,
        batch_size: int = 50,
        bind_ip_first: bool = True,
    ) -> int:
        await self._bind_if_requested(bind_ip_first)
        platform = platform or self.settings.default_platform
        saved = 0
        for start in range(0, len(market_hash_names), batch_size):
            batch = market_hash_names[start : start + batch_size]
            data = await self.client.get_prices_by_market_hash_name(batch)
            quotes = list(quotes_from_csqaq_price_response(data, platform=platform).values())
            saved += self.store.save_quotes(quotes)
        self.store.record_sync_run("prices", "ok", f"saved={saved}")
        return saved

    async def refresh_cached_prices(
        self,
        *,
        platform: str | None = None,
        limit: int | None = None,
        bind_ip_first: bool = True,
    ) -> int:
        rows = self.store.list_market_goods(limit=limit)
        names = [row["market_hash_name"] for row in rows if row.get("market_hash_name")]
        return await self.refresh_prices(
            names,
            platform=platform,
            bind_ip_first=bind_ip_first,
        )

    async def sync_histories(
        self,
        *,
        platform: str | None = None,
        limit: int = 50,
        period: str = "90",
        bind_ip_first: bool = True,
    ) -> int:
        await self._bind_if_requested(bind_ip_first)
        platform = platform or self.settings.default_platform
        rows = self.store.list_market_goods(limit=limit)
        saved = 0
        for row in rows:
            good_id = row.get("source_good_id")
            if good_id is None:
                continue
            chart = await self.client.get_chart(
                good_id, period=period, platform=_platform_code(platform)
            )
            history = history_from_csqaq_chart(row["market_hash_name"], chart)
            saved += self.store.save_history(history, platform)
        self.store.record_sync_run("histories", "ok", f"saved={saved}")
        return saved

    def _save_good_infos(self, rows: list[dict[str, Any]], platform: str) -> SyncSummary:
        templates = templates_from_csqaq_rows(rows)
        market_goods = market_goods_from_csqaq_rows(rows)
        quotes = list(quotes_from_good_infos(rows, platform=platform).values())
        self.store.save_templates(templates)
        self.store.save_market_goods(market_goods)
        self.store.save_quotes(quotes)
        return SyncSummary(
            goods_details=len(rows),
            templates=len(templates),
            market_goods=len(market_goods),
            quotes=len(quotes),
        )

    async def _bind_if_requested(self, enabled: bool) -> str | None:
        if not enabled:
            return None
        try:
            return await self.client.ensure_bound(force=False)
        except Exception as exc:
            return f"IP 自动绑定失败，继续尝试数据请求：{exc}"

    async def _resolve_container_name(self, container_id: int) -> str:
        try:
            rows = _extract_list(await self.client.get_container_list())
        except Exception:
            return f"container:{container_id}"
        for row in rows:
            if not isinstance(row, dict):
                continue
            try:
                row_id = int(row.get("id"))
            except (TypeError, ValueError):
                continue
            if row_id == container_id:
                return _container_display_name(row)
        return f"container:{container_id}"


def _merge(left: SyncSummary, right: SyncSummary) -> SyncSummary:
    return SyncSummary(
        containers=left.containers + right.containers,
        container_items=left.container_items + right.container_items,
        good_index=left.good_index + right.good_index,
        goods_details=left.goods_details + right.goods_details,
        templates=left.templates + right.templates,
        market_goods=left.market_goods + right.market_goods,
        quotes=left.quotes + right.quotes,
        history_rows=left.history_rows + right.history_rows,
        bind_message=right.bind_message or left.bind_message,
    )


def _extract_list(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if not isinstance(data, dict):
        return []
    for key in ["template_info", "list", "items", "rows", "data", "records", "result"]:
        value = data.get(key)
        if isinstance(value, list):
            return [row for row in value if isinstance(row, dict)]
        if isinstance(value, dict):
            nested = _extract_list(value)
            if nested:
                return nested
    return []


def _container_display_name(row: dict[str, Any]) -> str:
    return str(row.get("name") or row.get("container") or row.get("comment") or f"container:{row.get('id')}")


def _platform_code(platform: str) -> int:
    return {
        "buff": 1,
        "yyyp": 2,
        "steam": 3,
        "c5": 4,
        "igxe": 5,
        "eco": 6,
    }.get(platform, 1)


async def sync_sample(settings: Settings, container_limit: int, detail_limit: int) -> SyncSummary:
    service = CSQAQSyncService(settings)
    return await service.sync_containers(
        container_limit=container_limit,
        detail_limit=detail_limit,
    )
