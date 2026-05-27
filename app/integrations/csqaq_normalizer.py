from __future__ import annotations

import re
from typing import Any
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


def quotes_from_csqaq_price_response(data: dict[str, Any], platform: str = "buff") -> dict[str, MarketQuote]:
    success = data.get("success", data)
    sell_price_key, sell_num_key, buy_price_key, buy_num_key = PLATFORM_FIELDS.get(
        platform, PLATFORM_FIELDS["buff"]
    )
    quotes: dict[str, MarketQuote] = {}
    for name, row in success.items():
        if not isinstance(row, dict):
            continue
        market_hash_name = row.get("marketHashName") or row.get("market_hash_name") or name
        sell_price = _first_number(row, sell_price_key, _snake(sell_price_key))
        if sell_price is None:
            continue
        quotes[market_hash_name] = MarketQuote(
            market_hash_name=market_hash_name,
            platform=platform,
            sell_price=sell_price,
            sell_num=int(_first_number(row, sell_num_key, _snake(sell_num_key)) or 0),
            buy_price=_first_number(row, buy_price_key, _snake(buy_price_key)),
            buy_num=int(_first_number(row, buy_num_key, _snake(buy_num_key)) or 0),
            turnover_7d=int(row.get("turnover_number") or row.get("turnover7d") or 0),
        )
    return quotes


def quotes_from_good_infos(rows: list[dict[str, Any]], platform: str = "buff") -> dict[str, MarketQuote]:
    sell_price_key, sell_num_key, buy_price_key, buy_num_key = PLATFORM_FIELDS.get(
        platform, PLATFORM_FIELDS["buff"]
    )
    quotes: dict[str, MarketQuote] = {}
    for row in rows:
        market_hash_name = row.get("market_hash_name")
        if not market_hash_name:
            continue
        sell_price = _first_number(row, sell_price_key, _snake(sell_price_key))
        if sell_price is None:
            continue
        quotes[market_hash_name] = MarketQuote(
            market_hash_name=market_hash_name,
            platform=platform,
            sell_price=sell_price,
            sell_num=int(_first_number(row, sell_num_key, _snake(sell_num_key)) or 0),
            buy_price=_first_number(row, buy_price_key, _snake(buy_price_key)),
            buy_num=int(_first_number(row, buy_num_key, _snake(buy_num_key)) or 0),
            turnover_7d=int(row.get("turnover_number") or 0),
        )
    return quotes


def templates_from_csqaq_rows(rows: list[dict[str, Any]]) -> list[SkinTemplate]:
    grouped: dict[tuple[str, str, Rarity], list[dict[str, Any]]] = {}
    for row in rows:
        min_float = row.get("min_float")
        max_float = row.get("max_float")
        rarity = LOCALIZED_RARITY_MAP.get(row.get("rarity_localized_name"))
        group_hash_name = row.get("group_hash_name")
        if min_float is None or max_float is None or rarity is None or not group_hash_name:
            continue
        collection = _primary_collection(row)
        grouped.setdefault((group_hash_name, collection, rarity), []).append(row)

    templates: list[SkinTemplate] = []
    for index, ((group_hash_name, collection, rarity), group_rows) in enumerate(grouped.items()):
        min_float = min(float(row["min_float"]) for row in group_rows)
        max_float = max(float(row["max_float"]) for row in group_rows)
        sample = group_rows[0]
        base_name = _base_market_hash_name(sample.get("market_hash_name") or group_hash_name)
        special_kind = _special_kind(sample)
        templates.append(
            SkinTemplate(
                id=f"csqaq:{sample.get('id', index)}:{collection}",
                market_hash_base=base_name,
                collection=collection,
                rarity=rarity,
                min_float=min_float,
                max_float=max_float,
                source_good_id=sample.get("id"),
                stattrak_eligible=True,
                is_souvenir=base_name.startswith("Souvenir "),
                is_contraband=row_is_contraband(sample),
                special_kind=special_kind,
            )
        )
    return templates


def market_goods_from_csqaq_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    goods: list[dict[str, Any]] = []
    for row in rows:
        market_hash_name = row.get("market_hash_name")
        rarity = LOCALIZED_RARITY_MAP.get(row.get("rarity_localized_name"))
        if not market_hash_name or rarity is None:
            continue
        goods.append(
            {
                "market_hash_name": market_hash_name,
                "source_good_id": row.get("id"),
                "market_hash_base": _base_market_hash_name(market_hash_name),
                "collection": _primary_collection(row),
                "rarity": rarity.value,
                "wear": row.get("exterior_localized_name") or "",
                "min_float": float(row.get("min_float") or 0.0),
                "max_float": float(row.get("max_float") or 1.0),
                "special_kind": _special_kind(row).value,
            }
        )
    return goods


def history_from_csqaq_chart(market_hash_name: str, data: dict[str, Any]) -> PriceHistory:
    timestamps = [int(value) for value in data.get("timestamp") or []]
    prices = [float(value) for value in data.get("main_data") or []]
    volumes = [int(value or 0) for value in data.get("num_data") or []]
    length = min(len(timestamps), len(prices))
    return PriceHistory(
        market_hash_name=market_hash_name,
        timestamps=timestamps[:length],
        prices=prices[:length],
        volumes=volumes[:length],
    )


def row_is_contraband(row: dict[str, Any]) -> bool:
    return row.get("rarity_localized_name") == "违禁"


def _primary_collection(row: dict[str, Any]) -> str:
    containers = row.get("container") or []
    if containers:
        first = containers[0]
        return first.get("container") or first.get("name") or "unknown"
    return row.get("container_name") or "unknown"


def _base_market_hash_name(market_hash_name: str) -> str:
    name = re.sub(r"^StatTrak™\s+", "", market_hash_name)
    name = re.sub(r"^Souvenir\s+", "", name)
    return re.sub(r"\s+\((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)$", "", name)


def _special_kind(row: dict[str, Any]) -> SpecialKind:
    type_name = row.get("type_localized_name") or ""
    market_hash = row.get("market_hash_name") or ""
    if "手套" in type_name or "Gloves" in market_hash:
        return SpecialKind.GLOVE
    if "匕首" in type_name or "Knife" in market_hash or market_hash.startswith("★"):
        return SpecialKind.KNIFE
    return SpecialKind.NONE


def _first_number(row: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = row.get(key)
        if value is None:
            continue
        try:
            return float(value)
        except (TypeError, ValueError):
            continue
    return None


def _snake(camel: str) -> str:
    value = re.sub("(.)([A-Z][a-z]+)", r"\1_\2", camel)
    return re.sub("([a-z0-9])([A-Z])", r"\1_\2", value).lower()
