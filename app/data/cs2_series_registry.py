"""CS2 可炼金系列注册表 — 全部 weapon case + skin collection

用于数据采集时的名称匹配、混炉归属判断、炼金因子计算。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class SeriesRecord:
    id: str                      # 唯一标识
    english_name: str            # 英文名
    chinese_name: str            # 中文名
    type: Literal["case", "collection"]
    release_group: str           # 发布时间段或组
    priority_tier: int           # 1=一线热门, 2=二线, 3=其他
    tradeup_enabled: bool
    notes: str
    aliases: list[str]           # 别名(API名/简称/常见拼写)


# ══════════════════════════════════════════════════════════════
# 武器箱系列 (Case)
# ══════════════════════════════════════════════════════════════

CASES: list[SeriesRecord] = [
    SeriesRecord("fever_case",     "Fever Case",              "千瓦武器箱",       "case", "2024",   1, True, "最新武器箱之一，炼金活跃", [
        "Fever Case", "Kilowatt Case", "千瓦收藏品", "千瓦", "kilowatt"
    ]),
    SeriesRecord("gallery_case",   "Gallery Case",            "画廊武器箱",       "case", "2024",   1, True, "顶级炼金收藏品", [
        "Gallery Case", "Gallery", "画廊武器箱", "画廊", "gallery"
    ]),
    SeriesRecord("revolution_case","Revolution Case",         "变革武器箱",       "case", "2023",   1, True, "炼金热门", [
        "Revolution Case", "Revolution", "变革武器箱", "变革", "revolution"
    ]),
    SeriesRecord("recoil_case",    "Recoil Case",             "反冲武器箱",       "case", "2023",   2, True, "", [
        "Recoil Case", "Recoil", "反冲武器箱", "反冲", "recoil"
    ]),
    SeriesRecord("dreams_case",    "Dreams & Nightmares Case","梦魇武器箱",       "case", "2022",   2, True, "", [
        "Dreams & Nightmares Case", "Dreams & Nightmares", "梦魇武器箱", "梦魇", "dreams and nightmares"
    ]),
    SeriesRecord("riptide_case",   "Operation Riptide Case",  "激流大行动武器箱", "case", "2021",   2, True, "", [
        "Operation Riptide Case", "Riptide", "激流大行动", "激流"
    ]),
    SeriesRecord("snakebite_case", "Snakebite Case",          "蛇噬武器箱",       "case", "2021",   2, True, "", [
        "Snakebite Case", "Snakebite", "蛇噬武器箱", "蛇噬", "snakebite"
    ]),
    SeriesRecord("broken_fang_case","Operation Broken Fang Case","狂牙大行动武器箱","case","2020",2,True,"",[
        "Operation Broken Fang Case","Broken Fang","狂牙大行动","狂牙"
    ]),
    SeriesRecord("fracture_case",  "Fracture Case",           "裂空武器箱",       "case", "2020",   2, True, "", [
        "Fracture Case", "Fracture", "裂空武器箱", "裂空", "fracture"
    ]),
    SeriesRecord("prisma2_case",   "Prisma 2 Case",           "棱彩2号武器箱",    "case", "2020",   2, True, "", [
        "Prisma 2 Case", "Prisma 2", "棱彩2号武器箱", "棱彩2号", "棱彩2", "prisma 2"
    ]),
    SeriesRecord("shattered_web_case","Shattered Web Case",   "裂网大行动武器箱", "case", "2019",   2, True, "", [
        "Shattered Web Case", "Shattered Web", "裂网大行动", "裂网", "shattered web"
    ]),
    SeriesRecord("cs20_case",      "CS20 Case",               "CS20武器箱",       "case", "2019",   2, True, "", [
        "CS20 Case", "CS20", "cs20"
    ]),
    SeriesRecord("prisma_case",    "Prisma Case",             "棱彩武器箱",       "case", "2019",   2, True, "", [
        "Prisma Case", "Prisma", "棱彩武器箱", "棱彩", "prisma"
    ]),
    SeriesRecord("danger_zone_case","Danger Zone Case",       "头号特训武器箱",   "case", "2019",   2, True, "", [
        "Danger Zone Case", "Danger Zone", "头号特训", "命悬一线", "danger zone"
    ]),
    SeriesRecord("horizon_case",   "Horizon Case",            "地平线武器箱",     "case", "2018",   2, True, "", [
        "Horizon Case", "Horizon", "地平线武器箱", "地平线", "horizon"
    ]),
    SeriesRecord("clutch_case",    "Clutch Case",             "头号特训武器箱2",  "case", "2018",   3, True, "", [
        "Clutch Case", "Clutch", "clutch"
    ]),
    SeriesRecord("spectrum2_case", "Spectrum 2 Case",         "光谱2号武器箱",    "case", "2017",   2, True, "", [
        "Spectrum 2 Case", "Spectrum 2", "光谱2号武器箱", "光谱2号", "光谱2", "spectrum 2"
    ]),
    SeriesRecord("hydra_case",     "Operation Hydra Case",    "九头蛇大行动武器箱","case","2017",  2, True, "", [
        "Operation Hydra Case", "Hydra", "九头蛇大行动", "九头蛇", "hydra"
    ]),
    SeriesRecord("spectrum_case",  "Spectrum Case",           "光谱武器箱",       "case", "2017",   2, True, "", [
        "Spectrum Case", "Spectrum", "光谱武器箱", "光谱", "spectrum"
    ]),
    SeriesRecord("glove_case",     "Glove Case",              "手套武器箱",       "case", "2017",   2, True, "", [
        "Glove Case", "Glove", "手套武器箱", "手套", "glove"
    ]),
    SeriesRecord("gamma2_case",    "Gamma 2 Case",            "伽玛2号武器箱",    "case", "2016",   2, True, "", [
        "Gamma 2 Case", "Gamma 2", "伽玛2号武器箱", "伽玛2号", "伽玛2", "gamma 2"
    ]),
    SeriesRecord("gamma_case",     "Gamma Case",              "伽玛武器箱",       "case", "2016",   2, True, "", [
        "Gamma Case", "Gamma", "伽玛武器箱", "伽玛", "gamma"
    ]),
    SeriesRecord("chroma3_case",   "Chroma 3 Case",           "幻彩3号武器箱",    "case", "2016",   2, True, "", [
        "Chroma 3 Case", "Chroma 3", "幻彩3号武器箱", "幻彩3号", "幻彩3", "chroma 3"
    ]),
    SeriesRecord("wildfire_case",  "Operation Wildfire Case", "野火大行动武器箱", "case", "2016",   2, True, "", [
        "Operation Wildfire Case", "Wildfire", "野火大行动", "野火", "wildfire"
    ]),
    SeriesRecord("revolver_case",  "Revolver Case",           "左轮武器箱",       "case", "2016",   3, True, "", [
        "Revolver Case", "Revolver", "左轮武器箱", "左轮", "revolver"
    ]),
    SeriesRecord("shadow_case",    "Shadow Case",             "暗影武器箱",       "case", "2015",   3, True, "", [
        "Shadow Case", "Shadow", "暗影武器箱", "暗影", "shadow"
    ]),
    SeriesRecord("falchion_case",  "Falchion Case",           "弯曲猎手武器箱",   "case", "2015",   3, True, "", [
        "Falchion Case", "Falchion", "弯曲猎手武器箱", "弯曲猎手", "falchion"
    ]),
    SeriesRecord("chroma2_case",   "Chroma 2 Case",           "幻彩2号武器箱",    "case", "2015",   3, True, "", [
        "Chroma 2 Case", "Chroma 2", "幻彩2号武器箱", "幻彩2号", "幻彩2", "chroma 2"
    ]),
    SeriesRecord("chroma_case",    "Chroma Case",             "幻彩武器箱",       "case", "2015",   3, True, "", [
        "Chroma Case", "Chroma", "幻彩武器箱", "幻彩", "chroma"
    ]),
    SeriesRecord("vanguard_case",  "Operation Vanguard Case", "先锋大行动武器箱", "case", "2015",   3, True, "", [
        "Operation Vanguard Case", "Vanguard", "先锋大行动", "先锋", "vanguard"
    ]),
    SeriesRecord("esports2014_summer","eSports 2014 Summer Case","电竞2014夏季武器箱","case","2014",3,True,"",[
        "eSports 2014 Summer Case", "电竞2014夏季", "esports 2014 summer"
    ]),
    SeriesRecord("breakout_case",  "Operation Breakout Case", "突围大行动武器箱", "case", "2014",   3, True, "", [
        "Operation Breakout Case", "Breakout", "突围大行动", "突围", "breakout"
    ]),
    SeriesRecord("huntsman_case",  "Huntsman Weapon Case",    "猎杀者武器箱",     "case", "2014",   3, True, "", [
        "Huntsman Weapon Case", "Huntsman", "猎杀者武器箱", "猎杀者", "huntsman"
    ]),
    SeriesRecord("phoenix_case",   "Operation Phoenix Weapon Case","凤凰大行动武器箱","case","2014",3,True,"",[
        "Operation Phoenix Weapon Case","Phoenix","凤凰大行动","凤凰","phoenix"
    ]),
    SeriesRecord("esports2013_winter","eSports 2013 Winter Case","电竞2013冬季武器箱","case","2013",3,True,"",[
        "eSports 2013 Winter Case","电竞2013冬季","esports 2013 winter"
    ]),
    SeriesRecord("winter_offensive","Winter Offensive Weapon Case","冬季攻势武器箱","case","2013",3,True,"",[
        "Winter Offensive Weapon Case","Winter Offensive","冬季攻势","winter offensive"
    ]),
    SeriesRecord("csgo_weapon3",   "CS:GO Weapon Case 3",     "军火交易3号武器箱","case","2013",   3, True, "", [
        "CS:GO Weapon Case 3", "军火交易3号", "csgo weapon case 3", "weapon case 3"
    ]),
    SeriesRecord("bravo_case",     "Operation Bravo Case",    "英勇大行动武器箱", "case", "2013",   2, True, "经典老箱，火蛇来源", [
        "Operation Bravo Case", "Bravo", "英勇大行动", "英勇", "bravo"
    ]),
    SeriesRecord("esports2013_case","eSports 2013 Case",       "电竞2013武器箱",   "case", "2013",   3, True, "", [
        "eSports 2013 Case", "电竞2013", "esports 2013"
    ]),
    SeriesRecord("csgo_weapon2",   "CS:GO Weapon Case 2",     "军火交易2号武器箱","case", "2013",   3, True, "", [
        "CS:GO Weapon Case 2", "军火交易2号", "csgo weapon case 2", "weapon case 2"
    ]),
    SeriesRecord("csgo_weapon1",   "CS:GO Weapon Case",       "反恐精英武器箱",   "case", "2013",   3, True, "", [
        "CS:GO Weapon Case", "反恐精英武器箱", "csgo weapon case", "weapon case"
    ]),
]


# ══════════════════════════════════════════════════════════════
# 地图/皮肤收藏品 (Collection)
# ══════════════════════════════════════════════════════════════

COLLECTIONS: list[SeriesRecord] = [
    SeriesRecord("harlequin",     "Harlequin Collection",     "创世纪收藏品",     "collection", "2026", 1, True, "最新收藏品", [
        "Harlequin Collection", "Harlequin", "创世纪", "genesis", "harlequin"
    ]),
    SeriesRecord("ascent",        "Ascent Collection",        "攀升收藏品",       "collection", "2025", 1, True, "", [
        "Ascent Collection", "Ascent", "攀升", "ascent"
    ]),
    SeriesRecord("radiant",       "Radiant Collection",       "热辐射收藏品",     "collection", "2025", 1, True, "", [
        "Radiant Collection", "Radiant", "热辐射", "radiant"
    ]),
    SeriesRecord("boreal",        "Boreal Collection",        "寒带收藏品",       "collection", "2025", 1, True, "", [
        "Boreal Collection", "Boreal", "寒带", "boreal"
    ]),
    SeriesRecord("train2025",     "Train 2025 Collection",    "列车停放站2025收藏品","collection","2025",1,True,"",[
        "Train 2025 Collection", "Train 2025", "列车停放站2025", "train 2025"
    ]),
    SeriesRecord("sport_field",   "Sport & Field Collection", "狩猎运动收藏品",   "collection", "2025", 2, True, "", [
        "Sport & Field Collection", "Sport & Field", "狩猎运动", "sport field"
    ]),
    SeriesRecord("graphic_design","Graphic Design Collection","平面设计收藏品",   "collection", "2025", 2, True, "", [
        "Graphic Design Collection", "Graphic Design", "平面设计", "graphic design"
    ]),
    SeriesRecord("overpass2024",  "Overpass 2024 Collection", "死亡游乐园2024收藏品","collection","2024",1,True,"",[
        "Overpass 2024 Collection", "Overpass 2024", "死亡游乐园2024", "overpass 2024"
    ]),
    SeriesRecord("anubis",        "Anubis Collection",        "阿努比斯收藏品",   "collection", "2022", 1, True, "最活跃炼金收藏品", [
        "Anubis Collection", "Anubis", "阿努比斯", "anubis"
    ]),
    SeriesRecord("vertigo2021",   "Vertigo 2021 Collection",  "殒命大厦2021收藏品","collection","2021",2,True,"",[
        "Vertigo 2021 Collection","Vertigo 2021","殒命大厦2021","vertigo 2021"
    ]),
    SeriesRecord("mirage2021",    "Mirage 2021 Collection",   "荒漠迷城2021收藏品","collection","2021",1,True,"WELCOME TO THE JUNGLE来源",[
        "Mirage 2021 Collection","Mirage 2021","荒漠迷城2021","mirage 2021"
    ]),
    SeriesRecord("dust22021",     "Dust2 2021 Collection",    "炙热沙城II 2021收藏品","collection","2021",2,True,"",[
        "Dust2 2021 Collection","Dust2 2021","炙热沙城II 2021","dust2 2021","炙热沙城II"
    ]),
    SeriesRecord("train2021",     "Train 2021 Collection",    "列车停放站2021收藏品","collection","2021",2,True,"",[
        "Train 2021 Collection","Train 2021","列车停放站2021","train 2021"
    ]),
    SeriesRecord("ancient",       "Ancient Collection",       "远古收藏品",       "collection", "2020", 1, True, "AWP巨龙传说来源", [
        "Ancient Collection", "Ancient", "远古", "ancient"
    ]),
    SeriesRecord("control",       "Control Collection",       "控制收藏品",       "collection", "2020", 1, True, "AK金藤蔓来源", [
        "Control Collection", "Control", "控制", "control"
    ]),
    SeriesRecord("havoc",         "Havoc Collection",         "浩劫收藏品",       "collection", "2020", 2, True, "", [
        "Havoc Collection", "Havoc", "浩劫", "havoc"
    ]),
    SeriesRecord("norse",         "Norse Collection",         "挪威人收藏品",     "collection", "2019", 3, True, "", [
        "Norse Collection", "Norse", "挪威人", "norse"
    ]),
    SeriesRecord("canals",        "Canals Collection",        "运河水城收藏品",   "collection", "2018", 2, True, "", [
        "Canals Collection", "Canals", "运河水城", "canals"
    ]),
    SeriesRecord("st_marc",       "St Marc Collection",       "圣马克镇收藏品",   "collection", "2018", 2, True, "", [
        "St Marc Collection", "St Marc", "圣马克镇", "st marc"
    ]),
    SeriesRecord("inferno2018",   "Inferno 2018 Collection",  "炼狱小镇2018收藏品","collection","2018",2,True,"",[
        "Inferno 2018 Collection","Inferno 2018","炼狱小镇2018","inferno 2018"
    ]),
    SeriesRecord("nuke2018",      "Nuke 2018 Collection",     "核子危机2018收藏品","collection","2018",2,True,"",[
        "Nuke 2018 Collection","Nuke 2018","核子危机2018","nuke 2018"
    ]),
    SeriesRecord("gods_monsters", "Gods and Monsters Collection","神魔收藏品",    "collection", "2017", 3, True, "", [
        "Gods and Monsters Collection","Gods and Monsters","神魔","gods and monsters"
    ]),
    SeriesRecord("chop_shop",     "Chop Shop Collection",     "解体厂收藏品",     "collection", "2017", 3, True, "", [
        "Chop Shop Collection","Chop Shop","解体厂","chop shop"
    ]),
    SeriesRecord("rising_sun",    "Rising Sun Collection",    "旭日收藏品",       "collection", "2017", 3, True, "", [
        "Rising Sun Collection","Rising Sun","旭日","rising sun"
    ]),
    SeriesRecord("cache",         "Cache Collection",         "死城之谜收藏品",   "collection", "2017", 3, True, "", [
        "Cache Collection","Cache","死城之谜","cache"
    ]),
    SeriesRecord("overpass",      "Overpass Collection",      "死亡游乐园收藏品", "collection", "2016", 3, True, "", [
        "Overpass Collection","Overpass","死亡游乐园","overpass"
    ]),
    SeriesRecord("cobblestone",   "Cobblestone Collection",   "古堡激战收藏品",   "collection", "2016", 2, True, "Dragon Lore来源", [
        "Cobblestone Collection","Cobblestone","古堡激战","cobblestone"
    ]),
    SeriesRecord("baggage",       "Baggage Collection",       "行李仓库收藏品",   "collection", "2016", 3, True, "", [
        "Baggage Collection","Baggage","行李仓库","baggage"
    ]),
    SeriesRecord("bank",          "Bank Collection",          "金库危机收藏品",   "collection", "2016", 3, True, "", [
        "Bank Collection","Bank","金库危机","bank"
    ]),
    SeriesRecord("dust2_old",     "Dust2 Collection",        "炙热沙城收藏品",   "collection", "2015", 3, True, "", [
        "Dust2 Collection","Dust2","炙热沙城","dust2"
    ]),
    SeriesRecord("train_old",     "Train Collection",         "列车停放站收藏品", "collection", "2015", 3, True, "", [
        "Train Collection","Train","列车停放站","train"
    ]),
    SeriesRecord("mirage_old",    "Mirage Collection",        "荒漠迷城收藏品",   "collection", "2015", 3, True, "", [
        "Mirage Collection","Mirage","荒漠迷城","mirage"
    ]),
    SeriesRecord("italy",         "Italy Collection",         "意大利小镇收藏品", "collection", "2015", 3, True, "", [
        "Italy Collection","Italy","意大利小镇","italy"
    ]),
    SeriesRecord("lake",          "Lake Collection",          "湖畔激战收藏品",   "collection", "2015", 3, True, "", [
        "Lake Collection","Lake","湖畔激战","lake"
    ]),
    SeriesRecord("safehouse",     "Safehouse Collection",     "安全处所收藏品",   "collection", "2015", 3, True, "", [
        "Safehouse Collection","Safehouse","安全处所","safehouse"
    ]),
    SeriesRecord("alpha",         "Alpha Collection",         "阿尔法收藏品",     "collection", "2014", 3, True, "", [
        "Alpha Collection","Alpha","阿尔法","alpha"
    ]),
    SeriesRecord("dust",          "Dust Collection",          "炙热沙城1收藏品",  "collection", "2014", 3, True, "", [
        "Dust Collection","Dust","dust"
    ]),
    SeriesRecord("aztec",         "Aztec Collection",         "阿兹特克收藏品",   "collection", "2014", 3, True, "", [
        "Aztec Collection","Aztec","阿兹特克","aztec"
    ]),
    SeriesRecord("vertigo_old",   "Vertigo Collection",       "殒命大厦收藏品",   "collection", "2014", 3, True, "", [
        "Vertigo Collection","Vertigo","殒命大厦","vertigo"
    ]),
    SeriesRecord("inferno_old",   "Inferno Collection",       "炼狱小镇收藏品",   "collection", "2014", 3, True, "", [
        "Inferno Collection","Inferno","炼狱小镇","inferno"
    ]),
    SeriesRecord("militia",       "Militia Collection",       "佣兵训练营收藏品", "collection", "2014", 3, True, "", [
        "Militia Collection","Militia","佣兵训练营","militia"
    ]),
    SeriesRecord("nuke_old",      "Nuke Collection",          "核子危机收藏品",   "collection", "2014", 3, True, "", [
        "Nuke Collection","Nuke","核子危机","nuke"
    ]),
    SeriesRecord("office",        "Office Collection",        "办公室收藏品",     "collection", "2014", 3, True, "", [
        "Office Collection","Office","办公室","office"
    ]),
    SeriesRecord("assault",       "Assault Collection",       "仓库突击收藏品",   "collection", "2014", 3, True, "", [
        "Assault Collection","Assault","仓库突击","assault"
    ]),
]


# ══════════════════════════════════════════════════════════════
# 统一查询
# ══════════════════════════════════════════════════════════════

ALL_SERIES: list[SeriesRecord] = CASES + COLLECTIONS

_BY_ID: dict[str, SeriesRecord] = {s.id: s for s in ALL_SERIES}
_BY_ALIAS: dict[str, SeriesRecord] = {}
for s in ALL_SERIES:
    for a in s.aliases:
        _BY_ALIAS[a.lower()] = s
    _BY_ALIAS[s.english_name.lower()] = s
    _BY_ALIAS[s.chinese_name.lower()] = s


def lookup(name: str) -> SeriesRecord | None:
    """通过任意名称查找系列"""
    return _BY_ALIAS.get(name.lower().strip())


def get_by_id(series_id: str) -> SeriesRecord | None:
    return _BY_ID.get(series_id)


def list_by_type(typ: str) -> list[SeriesRecord]:
    return [s for s in ALL_SERIES if s.type == typ]


def list_by_tier(tier: int) -> list[SeriesRecord]:
    return [s for s in ALL_SERIES if s.priority_tier == tier]


def all_tradeup_series() -> list[SeriesRecord]:
    return [s for s in ALL_SERIES if s.tradeup_enabled]


def all_case_names() -> list[str]:
    return [s.english_name for s in CASES]


def all_collection_names() -> list[str]:
    return [s.english_name for s in COLLECTIONS]


def get_aliases_for_api_matching(name: str) -> list[str]:
    """给 API 返回的名字找所有可能匹配的 alias"""
    s = lookup(name)
    if s:
        return s.aliases
    return [name]
