"""Shared filters for CS2 trade-up data collection and search."""

from __future__ import annotations

import re
from typing import Any

from app.domain.enums import Rarity, SpecialKind


BLOCKED_ITEM_KEYWORDS = (
    "Sticker",
    "Patch",
    "Music Kit",
    "Collectible",
    "Graffiti",
    "Charm",
    "Agent",
    "Capsule",
    "Case Key",
    "Pass",
    "Pin",
    "印花",
    "贴纸",
    "胶囊",
    "音乐盒",
    "探员",
    "布章",
    "涂鸦",
    "挂件",
    "钥匙",
    "通行证",
    "徽章",
)

BLOCKED_CONTAINER_KEYWORDS = (
    "Sticker",
    "Patch",
    "Music Kit",
    "Capsule",
    "Agent",
    "Charm",
    "Souvenir Package",
    "印花",
    "贴纸",
    "胶囊",
    "音乐盒",
    "探员",
    "布章",
    "涂鸦",
    "挂件",
    "纪念包",
    "纪念品包",
)

WEAPON_TYPE_HINTS = (
    "AK-47",
    "M4A1",
    "M4A4",
    "AWP",
    "USP",
    "Glock",
    "Desert Eagle",
    "P250",
    "Five-SeveN",
    "FAMAS",
    "Galil",
    "AUG",
    "SG 553",
    "SSG 08",
    "MAC-10",
    "MP9",
    "MP7",
    "MP5-SD",
    "UMP-45",
    "P90",
    "PP-Bizon",
    "XM1014",
    "MAG-7",
    "Nova",
    "Sawed-Off",
    "M249",
    "Negev",
    "Tec-9",
    "CZ75",
    "R8",
    "SCAR-20",
    "G3SG1",
)


def blocked_by_keyword(value: str | None, *, container: bool = False) -> bool:
    text = value or ""
    keywords = BLOCKED_CONTAINER_KEYWORDS if container else BLOCKED_ITEM_KEYWORDS
    return any(keyword.lower() in text.lower() for keyword in keywords)


def is_tradeup_container_name(name: str | None, aliases: list[str] | None = None) -> bool:
    text = name or ""
    if not text or blocked_by_keyword(text, container=True):
        return False
    if aliases and any(alias and alias.lower() in text.lower() for alias in aliases):
        return True
    return "武器箱" in text or "收藏品" in text or "Case" in text or "Collection" in text


def is_tradeup_market_name(value: str | None) -> bool:
    text = value or ""
    if not text or blocked_by_keyword(text):
        return False
    if "Knife" in text or "Gloves" in text or "刀" in text or "手套" in text:
        return True
    if any(hint.lower() in text.lower() for hint in WEAPON_TYPE_HINTS):
        return True
    return "|" in text and not re.search(r"\b(Container|Case|Capsule)\b", text, flags=re.I)


def is_tradeup_template_like(item: Any) -> bool:
    name = f"{getattr(item, 'localized_name', '') or ''} {getattr(item, 'market_hash_base', '') or ''}"
    special_kind = getattr(item, "special_kind", SpecialKind.NONE)
    rarity = getattr(item, "rarity", None)
    if blocked_by_keyword(name):
        return False
    if getattr(item, "is_contraband", False):
        return False
    if special_kind != SpecialKind.NONE:
        return False
    if rarity == Rarity.EXTRAORDINARY:
        return False
    return is_tradeup_market_name(name)


def row_looks_tradeup_related(row: dict[str, Any]) -> bool:
    values = [
        row.get("market_hash_name"),
        row.get("marketHashName"),
        row.get("market_hash_base"),
        row.get("marketHashBase"),
        row.get("group_hash_name"),
        row.get("groupHashName"),
        row.get("name"),
        row.get("short_name"),
        row.get("shortName"),
        row.get("type_localized_name"),
        row.get("typeLocalizedName"),
    ]
    joined = " ".join(str(v) for v in values if v)
    if blocked_by_keyword(joined):
        return False
    return is_tradeup_market_name(joined)
