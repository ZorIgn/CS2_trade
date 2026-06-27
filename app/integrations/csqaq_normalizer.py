from __future__ import annotations

import re
from typing import Any

from app.data.tradeup_filters import row_looks_tradeup_related
from app.domain.enums import LOCALIZED_RARITY_MAP, Rarity, SpecialKind
from app.domain.models import MarketQuote, PriceHistory, SkinTemplate


PLATFORM_FIELDS = {
    "buff": ("buffSellPrice", "buffSellNum", "buffBuyPrice", "buffBuyNum"),
    "yyyp": ("yyypSellPrice", "yyypSellNum", "yyypBuyPrice", "yyypBuyNum"),
    "steam": ("steamSellPrice", "steamSellNum", "steamBuyPrice", "steamBuyNum"),
    "c5": ("c5SellPrice", "c5SellNum", "c5BuyPrice", "c5BuyNum"),
    "igxe": ("igxeSellPrice", "igxeSellNum", "igxeBuyPrice", "igxeBuyNum"),
    "eco": ("ecoSellPrice", "ecoSellNum", "ecoBuyPrice", "ecoBuyNum"),
}
PLATFORM_ORDER = ("buff", "yyyp", "c5", "igxe", "eco", "steam")
BEST_PLATFORM_VALUES = {"best", "any", "market", "all"}


def quotes_from_csqaq_price_response(
    data: dict[str, Any], platform: str = "buff"
) -> dict[str, MarketQuote]:
    quotes: dict[str, MarketQuote] = {}
    platform_key = (platform or "buff").lower()
    for name, row in _iter_price_rows(data):
        market_hash_name = row.get("marketHashName") or row.get("market_hash_name") or name
        quote = _best_market_quote(row, market_hash_name) if platform_key in BEST_PLATFORM_VALUES else _market_quote_for_platform(
            row, market_hash_name, platform_key, include_generic=True
        )
        if quote is None:
            continue
        quotes[quote.market_hash_name] = quote
    return quotes


def quotes_from_good_infos(
    rows: list[dict[str, Any]], platform: str = "buff"
) -> dict[str, MarketQuote]:
    quotes: dict[str, MarketQuote] = {}
    platform_key = (platform or "buff").lower()
    for row in rows:
        market_hash_name = row.get("market_hash_name") or row.get("marketHashName")
        if not market_hash_name:
            continue
        quote = _best_market_quote(row, market_hash_name) if platform_key in BEST_PLATFORM_VALUES else _market_quote_for_platform(
            row, market_hash_name, platform_key, include_generic=True
        )
        if quote is None:
            continue
        quotes[quote.market_hash_name] = quote
    return quotes


def templates_from_csqaq_rows(rows: list[dict[str, Any]]) -> list[SkinTemplate]:
    grouped: dict[tuple[str, str, Rarity], list[dict[str, Any]]] = {}
    for row in rows:
        if not row_looks_tradeup_related(row):
            continue
        min_float = _first_number(row, "min_float", "minFloat")
        max_float = _first_number(row, "max_float", "maxFloat")
        special_kind = _special_kind(row)
        rarity = _rarity_from_row(row)
        if special_kind != SpecialKind.NONE:
            rarity = Rarity.EXTRAORDINARY
        group_hash_name = row.get("group_hash_name") or row.get("groupHashName")
        market_hash_name = row.get("market_hash_name") or row.get("marketHashName")
        if not group_hash_name and market_hash_name:
            group_hash_name = _base_market_hash_name(market_hash_name)
        if min_float is None or max_float is None or rarity is None or not group_hash_name:
            continue
        for collection in _collections(row):
            grouped.setdefault((group_hash_name, collection, rarity), []).append(row)

    templates: list[SkinTemplate] = []
    for index, ((group_hash_name, collection, rarity), group_rows) in enumerate(grouped.items()):
        min_float = min(float(_first_number(row, "min_float", "minFloat") or 0) for row in group_rows)
        max_float = max(float(_first_number(row, "max_float", "maxFloat") or 1) for row in group_rows)
        sample = group_rows[0]
        raw_market_hash = sample.get("market_hash_name") or sample.get("marketHashName") or group_hash_name
        base_name = _base_market_hash_name(raw_market_hash)
        localized_name = _base_localized_name(
            sample.get("name") or sample.get("short_name") or sample.get("shortName") or ""
        )
        special_kind = _special_kind(sample)
        if special_kind != SpecialKind.NONE:
            rarity = Rarity.EXTRAORDINARY
        is_souvenir = raw_market_hash.startswith("Souvenir ")
        templates.append(
            SkinTemplate(
                id=f"csqaq:{sample.get('id', index)}:{collection}",
                market_hash_base=base_name,
                collection=collection,
                rarity=rarity,
                min_float=min_float,
                max_float=max_float,
                source_good_id=_safe_int(sample.get("id")),
                localized_name=localized_name or None,
                image_url=_image_url(sample),
                stattrak_eligible=not is_souvenir,
                is_souvenir=is_souvenir,
                is_contraband=row_is_contraband(sample),
                special_kind=special_kind,
            )
        )
    return templates


def market_goods_from_csqaq_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    goods: list[dict[str, Any]] = []
    for row in rows:
        if not row_looks_tradeup_related(row):
            continue
        market_hash_name = row.get("market_hash_name") or row.get("marketHashName")
        special_kind = _special_kind(row)
        rarity = _rarity_from_row(row)
        if special_kind != SpecialKind.NONE:
            rarity = Rarity.EXTRAORDINARY
        if not market_hash_name or rarity is None:
            continue
        goods.append(
            {
                "market_hash_name": market_hash_name,
                "source_good_id": _safe_int(row.get("id")),
                "market_hash_base": _base_market_hash_name(market_hash_name),
                "localized_name": _base_localized_name(
                    row.get("name") or row.get("short_name") or row.get("shortName") or ""
                )
                or None,
                "image_url": _image_url(row),
                "collection": _primary_collection(row),
                "rarity": rarity.value,
                "wear": row.get("exterior_localized_name")
                or row.get("exteriorLocalizedName")
                or _wear_from_market_hash(market_hash_name)
                or "",
                "min_float": float(_first_number(row, "min_float", "minFloat") or 0.0),
                "max_float": float(_first_number(row, "max_float", "maxFloat") or 1.0),
                "special_kind": special_kind.value,
            }
        )
    return goods


def history_from_csqaq_chart(market_hash_name: str, data: dict[str, Any]) -> PriceHistory:
    if not isinstance(data, dict):
        return PriceHistory(market_hash_name=market_hash_name, timestamps=[], prices=[], volumes=[])

    timestamps = [int(value) for value in data.get("timestamp") or data.get("timestamps") or []]
    prices = [float(value) for value in data.get("main_data") or data.get("mainData") or []]
    volumes = [int(value or 0) for value in data.get("num_data") or data.get("numData") or []]

    if not timestamps and isinstance(data.get("kline"), list):
        for row in data["kline"]:
            if not isinstance(row, dict):
                continue
            ts = row.get("t") or row.get("timestamp")
            close = row.get("c") or row.get("close")
            if ts is not None and close is not None:
                timestamps.append(int(ts))
                prices.append(float(close))
                volumes.append(int(row.get("v") or row.get("volume") or 0))

    length = min(len(timestamps), len(prices))
    return PriceHistory(
        market_hash_name=market_hash_name,
        timestamps=timestamps[:length],
        prices=prices[:length],
        volumes=volumes[:length],
    )


def row_is_contraband(row: dict[str, Any]) -> bool:
    rarity = row.get("rarity_localized_name") or row.get("rarityLocalizedName") or ""
    return rarity in {"违禁", "Contraband"}


def _rarity_from_row(row: dict[str, Any]) -> Rarity | None:
    value = (
        row.get("rarity_localized_name")
        or row.get("rarityLocalizedName")
        or row.get("rarity")
        or row.get("rln")
    )
    return LOCALIZED_RARITY_MAP.get(value)


def _primary_collection(row: dict[str, Any]) -> str:
    return _collections(row)[0]


def _collections(row: dict[str, Any]) -> list[str]:
    if row.get("_sync_collection"):
        return [str(row["_sync_collection"])]

    containers = row.get("container") or row.get("containers") or []
    names: list[str] = []
    if isinstance(containers, list):
        for first in containers:
            if not isinstance(first, dict):
                continue
            name = (
                first.get("name")
                or first.get("container")
                or first.get("collection")
                or first.get("container_name")
            )
            if name and name not in names:
                names.append(name)
    if names:
        return names

    container = row.get("container_name") or row.get("containerName") or row.get("collection")
    if container:
        return [str(container)]
    return ["unknown"]


def collection_name_for_container(row: dict[str, Any], container_id: int) -> str | None:
    containers = row.get("container") or row.get("containers") or []
    if isinstance(containers, list):
        for item in containers:
            if not isinstance(item, dict):
                continue
            try:
                item_id = int(item.get("id"))
            except (TypeError, ValueError):
                continue
            if item_id == container_id:
                return item.get("name") or item.get("container") or item.get("collection")
    return None


def image_url_from_container_row(row: dict[str, Any]) -> str | None:
    if not isinstance(row, dict):
        return None
    return row.get("img") or row.get("url") or row.get("icon_url")


def good_index_from_csqaq(data: Any) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for row in _iter_good_index_rows(data):
        good_id = _safe_int(row.get("id"))
        market_hash_name = row.get("market_hash_name") or row.get("marketHashName")
        localized_name = row.get("name") or row.get("value") or row.get("short_name")
        if good_id is None or not market_hash_name:
            continue
        rows.append(
            {
                "good_id": good_id,
                "localized_name": localized_name,
                "market_hash_name": market_hash_name,
            }
        )
    return rows


def container_rows_from_csqaq(data: Any) -> list[dict[str, Any]]:
    rows = data if isinstance(data, list) else []
    containers: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        container_id = _safe_int(row.get("id"))
        if container_id is None:
            continue
        containers.append(
            {
                "container_id": container_id,
                "name": row.get("name") or row.get("container") or f"container:{container_id}",
                "image_url": image_url_from_container_row(row),
                "comment": row.get("comment"),
                "created_at": row.get("created_at") or row.get("createdAt"),
            }
        )
    return containers


def container_items_from_csqaq(container_id: int, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for row in rows:
        good_id = _safe_int(row.get("id"))
        if good_id is None:
            continue
        items.append(
            {
                "container_id": container_id,
                "good_id": good_id,
                "localized_name": row.get("short_name") or row.get("name"),
                "image_url": _image_url(row),
                "rarity": row.get("rln") or row.get("rarity_localized_name"),
                "quality": row.get("qln") or row.get("quality_localized_name"),
                "price": _first_number(row, "price"),
            }
        )
    return items


def _base_market_hash_name(market_hash_name: str) -> str:
    name = re.sub(r"^StatTrak™\s+", "", market_hash_name)
    name = re.sub(r"^Souvenir\s+", "", name)
    return re.sub(
        r"\s+\((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)$",
        "",
        name,
    )


def _iter_good_index_rows(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if not isinstance(data, dict):
        return []
    if all(isinstance(value, dict) for value in data.values()):
        return [row for row in data.values() if isinstance(row, dict)]
    nested = data.get("data")
    if isinstance(nested, dict):
        return _iter_good_index_rows(nested)
    return []


def _base_localized_name(localized_name: str) -> str:
    name = localized_name.strip()
    name = re.sub(r"^纪念品\s+", "", name)
    name = re.sub(r"^StatTrak™\s+", "", name)
    return re.sub(
        r"\s*[\(（](崭新出厂|略有磨损|久经沙场|破损不堪|战痕累累|Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)[\)）]\s*$",
        "",
        name,
    )


def _wear_from_market_hash(market_hash_name: str) -> str | None:
    match = re.search(
        r"\((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)$",
        market_hash_name,
    )
    return match.group(1) if match else None


def _special_kind(row: dict[str, Any]) -> SpecialKind:
    type_name = row.get("type_localized_name") or row.get("typeLocalizedName") or ""
    market_hash = row.get("market_hash_name") or row.get("marketHashName") or ""
    combined = f"{type_name} {market_hash}"
    if "手套" in combined or "Glove" in combined:
        return SpecialKind.GLOVE
    if "匕首" in combined or "刀" in type_name or "Knife" in combined or market_hash.startswith("★"):
        return SpecialKind.KNIFE
    return SpecialKind.NONE


def _image_url(row: dict[str, Any]) -> str | None:
    return row.get("image_url") or row.get("imageUrl") or row.get("img") or row.get("icon_url")


def _first_number(row: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = row.get(key)
        if value is None or value == "":
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _iter_price_rows(data: Any) -> list[tuple[str, dict[str, Any]]]:
    if isinstance(data, list):
        return [
            (str(row.get("marketHashName") or row.get("market_hash_name") or row.get("name") or index), row)
            for index, row in enumerate(data)
            if isinstance(row, dict)
        ]
    if not isinstance(data, dict):
        return []
    for key in ("success", "data", "items", "rows", "result"):
        nested = data.get(key)
        if nested is data:
            continue
        nested_rows = _iter_price_rows(nested)
        if nested_rows:
            return nested_rows
    return [(str(name), row) for name, row in data.items() if isinstance(row, dict)]


def _market_quote_for_platform(
    row: dict[str, Any],
    market_hash_name: str,
    platform: str,
    *,
    include_generic: bool,
) -> MarketQuote | None:
    platform_key = platform if platform in PLATFORM_FIELDS else "buff"
    sell_price_key, sell_num_key, buy_price_key, buy_num_key = PLATFORM_FIELDS[platform_key]
    sell_price = _first_number(
        row,
        *_price_field_candidates(
            sell_price_key, platform_key, "sell_price", include_generic=include_generic
        ),
    )
    if sell_price is None or sell_price <= 0:
        return None
    return MarketQuote(
        market_hash_name=market_hash_name,
        platform=platform_key,
        sell_price=sell_price,
        sell_num=int(
            _first_number(
                row,
                *_price_field_candidates(
                    sell_num_key, platform_key, "sell_num", include_generic=include_generic
                ),
            )
            or 0
        ),
        buy_price=_first_number(
            row,
            *_price_field_candidates(
                buy_price_key, platform_key, "buy_price", include_generic=include_generic
            ),
        ),
        buy_num=int(
            _first_number(
                row,
                *_price_field_candidates(
                    buy_num_key, platform_key, "buy_num", include_generic=include_generic
                ),
            )
            or 0
        ),
        turnover_7d=int(
            _first_number(row, "turnover_number", "turnoverNumber", "turnover7d", "volume_7d")
            or 0
        ),
    )


def _best_market_quote(row: dict[str, Any], market_hash_name: str) -> MarketQuote | None:
    quotes = [
        quote
        for platform in PLATFORM_ORDER
        if (quote := _market_quote_for_platform(row, market_hash_name, platform, include_generic=False))
        is not None
    ]
    if not quotes:
        return _market_quote_for_platform(row, market_hash_name, "buff", include_generic=True)
    return min(quotes, key=lambda q: (q.sell_price, PLATFORM_ORDER.index(q.platform)))


def _price_field_candidates(
    camel_key: str,
    platform: str,
    generic: str,
    *,
    include_generic: bool = True,
) -> tuple[str, ...]:
    snake = _snake(camel_key)
    compact = snake.replace("_", "")
    title_generic = "".join(part.title() for part in generic.split("_"))
    platform_specific = (
        camel_key,
        snake,
        compact,
        f"{platform}_{generic}",
        f"{platform}{title_generic}",
        f"{platform}_price" if generic == "sell_price" else generic,
        f"{platform}Price" if generic == "sell_price" else generic,
        f"{platform}_{generic.replace('_price', '')}",
        f"{platform}{title_generic.replace('Price', '')}",
    )
    if not include_generic:
        return platform_specific
    return platform_specific + (
        generic,
        _snake(generic),
        generic.replace("_", ""),
        "sellPrice" if generic == "sell_price" else generic,
        "lowestPrice" if generic == "sell_price" else generic,
        "minPrice" if generic == "sell_price" else generic,
        "price" if generic == "sell_price" else generic,
    )


def _safe_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _snake(camel: str) -> str:
    value = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", camel)
    return re.sub("([a-z0-9])([A-Z])", r"\1_\2", value).lower()
