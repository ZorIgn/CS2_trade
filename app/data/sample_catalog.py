from __future__ import annotations

from app.domain.enums import Rarity, SpecialKind
from app.domain.models import Catalog, MarketQuote, SkinTemplate


def sample_catalog() -> Catalog:
    skins = [
        SkinTemplate(
            id="kw_input_mp7_just_smile",
            market_hash_base="MP7 | Just Smile",
            localized_name="MP7 | 笑一个",
            collection="Kilowatt Collection",
            rarity=Rarity.RESTRICTED,
            min_float=0.00,
            max_float=1.00,
        ),
        SkinTemplate(
            id="kw_input_sawed_analog",
            market_hash_base="Sawed-Off | Analog Input",
            localized_name="截短霰弹枪 | 模拟输入",
            collection="Kilowatt Collection",
            rarity=Rarity.RESTRICTED,
            min_float=0.00,
            max_float=0.62,
        ),
        SkinTemplate(
            id="kw_output_m4_black_lotus",
            market_hash_base="M4A1-S | Black Lotus",
            localized_name="M4A1 消音型 | 黑莲花",
            collection="Kilowatt Collection",
            rarity=Rarity.CLASSIFIED,
            min_float=0.00,
            max_float=0.70,
        ),
        SkinTemplate(
            id="kw_output_usp_jawbreaker",
            market_hash_base="USP-S | Jawbreaker",
            localized_name="USP 消音版 | 破颚者",
            collection="Kilowatt Collection",
            rarity=Rarity.CLASSIFIED,
            min_float=0.00,
            max_float=1.00,
        ),
        SkinTemplate(
            id="kw_output_zeus_olympus",
            market_hash_base="Zeus x27 | Olympus",
            localized_name="宙斯 x27 | 奥林匹斯",
            collection="Kilowatt Collection",
            rarity=Rarity.CLASSIFIED,
            min_float=0.00,
            max_float=0.67,
        ),
        SkinTemplate(
            id="recoil_input_usps_ticket",
            market_hash_base="USP-S | Ticket to Hell",
            localized_name="USP 消音版 | 地狱门票",
            collection="Recoil Collection",
            rarity=Rarity.MIL_SPEC,
            min_float=0.00,
            max_float=0.76,
        ),
        SkinTemplate(
            id="recoil_output_ak_ice",
            market_hash_base="AK-47 | Ice Coaled",
            localized_name="AK-47 | 可燃冰",
            collection="Recoil Collection",
            rarity=Rarity.RESTRICTED,
            min_float=0.00,
            max_float=0.77,
        ),
        SkinTemplate(
            id="recoil_output_p250_visions",
            market_hash_base="P250 | Visions",
            localized_name="P250 | 幻象",
            collection="Recoil Collection",
            rarity=Rarity.RESTRICTED,
            min_float=0.00,
            max_float=0.70,
        ),
        SkinTemplate(
            id="chroma_input_m4_dragon",
            market_hash_base="M4A4 | 龍王 (Dragon King)",
            localized_name="M4A4 | 龙王",
            collection="Chroma Case",
            rarity=Rarity.COVERT,
            min_float=0.00,
            max_float=0.75,
        ),
        SkinTemplate(
            id="chroma_knife_bayonet_doppler",
            market_hash_base="★ Bayonet | Doppler",
            localized_name="刺刀 | 多普勒",
            collection="Chroma Case",
            rarity=Rarity.EXTRAORDINARY,
            min_float=0.00,
            max_float=0.08,
            special_kind=SpecialKind.KNIFE,
        ),
        SkinTemplate(
            id="chroma_knife_flip_tiger",
            market_hash_base="★ Flip Knife | Tiger Tooth",
            localized_name="折刀 | 虎牙",
            collection="Chroma Case",
            rarity=Rarity.EXTRAORDINARY,
            min_float=0.00,
            max_float=0.08,
            special_kind=SpecialKind.KNIFE,
        ),
    ]
    return Catalog(skins=skins)


def sample_quotes(platform: str = "buff") -> dict[str, MarketQuote]:
    data = [
        ("MP7 | Just Smile (Factory New)", 0.64, 120, 0.59, 80, 90),
        ("Sawed-Off | Analog Input (Factory New)", 0.80, 60, 0.73, 31, 44),
        ("M4A1-S | Black Lotus (Factory New)", 32.0, 42, 30.4, 18, 35),
        ("USP-S | Jawbreaker (Factory New)", 24.5, 38, 23.1, 12, 30),
        ("Zeus x27 | Olympus (Factory New)", 13.2, 80, 12.5, 20, 60),
        ("USP-S | Ticket to Hell (Factory New)", 1.25, 200, 1.15, 120, 180),
        ("AK-47 | Ice Coaled (Factory New)", 11.2, 70, 10.6, 20, 65),
        ("P250 | Visions (Factory New)", 8.4, 62, 7.9, 18, 58),
        ("M4A4 | 龍王 (Dragon King) (Factory New)", 185.0, 20, 178.0, 8, 16),
        ("★ Bayonet | Doppler (Factory New)", 4100.0, 44, 3950.0, 11, 30),
        ("★ Flip Knife | Tiger Tooth (Factory New)", 2600.0, 35, 2500.0, 9, 25),
    ]
    return {
        name: MarketQuote(
            market_hash_name=name,
            platform=platform,
            sell_price=sell,
            sell_num=sell_num,
            buy_price=buy,
            buy_num=buy_num,
            turnover_7d=turnover,
        )
        for name, sell, sell_num, buy, buy_num, turnover in data
    }


def all_sample_market_hash_names() -> list[str]:
    return sorted(sample_quotes().keys())
