"""经典炼金配方模板 — 15 个真实炉子 + 混炉 + 动态概率

模板用于生成候选配方和炉子级回测。
最终概率由真实数据库产物池计算，模板不写死概率。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.domain.models import Material, SkinTemplate


# ══════════════════════════════════════════════════════════════
# 配方模板数据类
# ══════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class SeriesMixEntry:
    """混炉中单个系列及其数量"""
    series_id: str        # 对应 cs2_series_registry 中的 id
    ratio: int            # 该系列件数
    input_rarity: str     # 该系列投入稀有度


@dataclass(frozen=True)
class TradeUpRecipeTemplate:
    """结构化炼金配方模板"""
    recipe_id: str
    name: str
    category: str           # "regular_10" | "special_5"
    ratios_label: str       # "9:1" "8:2" "7:3" "6:4" "5:5" "4:3:3"
    series_mix: list[SeriesMixEntry]  # 混炉系列配比
    input_rarity: str
    target_rarity: str
    stattrak: bool
    # 目标产物描述 (实际概率由引擎动态计算)
    target_output_descriptions: list[str]
    # 备注
    risk_tags: list[str]
    description: str
    tier: int               # 1=一线, 2=二线, 3=经典/其他


# ══════════════════════════════════════════════════════════════
# 15 个经典炉子模板
# ══════════════════════════════════════════════════════════════

CLASSIC_RECIPES: list[TradeUpRecipeTemplate] = [

    # 1. 地平线 × 幻彩炉 (9:1)
    TradeUpRecipeTemplate(
        recipe_id="horizon_chroma_9_1",
        name="地平线×幻彩 9打1炉",
        category="regular_10", ratios_label="9:1",
        series_mix=[
            SeriesMixEntry("horizon_case",  9, "restricted"),
            SeriesMixEntry("chroma_case",   1, "restricted"),
        ],
        input_rarity="restricted", target_rarity="classified", stattrak=False,
        target_output_descriptions=[
            "AK-47 | Neon Rider (45%)",
            "Desert Eagle | Code Red (45%)",
            "AWP | Neo-Noir (5%)",
            "Galil AR | Chatterbox (5%)",
        ],
        risk_tags=["经典炉", "高命中率", "Alpha来源"], description="9件地平线蓝皮+1件幻彩蓝皮，赌地平线保密品",
        tier=1,
    ),

    # 2. 反冲 × 地平线炉
    TradeUpRecipeTemplate(
        recipe_id="recoil_horizon_classified",
        name="反冲×地平线 保密炉",
        category="regular_10", ratios_label="9:1",
        series_mix=[
            SeriesMixEntry("horizon_case",  9, "classified"),
            SeriesMixEntry("recoil_case",   1, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=[
            "USP-S | Printstream (5%)",
            "Horizon Case 其他隐秘品",
        ],
        risk_tags=["高风险", "高回报", "Printstream"], description="9件地平线保密+1件反冲保密，赌USP-S Printstream",
        tier=1,
    ),

    # 3. 控制 × 浩劫炉 (8:2)
    TradeUpRecipeTemplate(
        recipe_id="control_havoc_8_2",
        name="控制×浩劫 8打2炉",
        category="regular_10", ratios_label="8:2",
        series_mix=[
            SeriesMixEntry("control",       8, "classified"),
            SeriesMixEntry("havoc",         2, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=["AK-47 | X-Ray", "AK-47 | Gold Arabesque (金藤蔓)"],
        risk_tags=["高风险", "金藤蔓", "经典组合"], description="8件控制保密+2件浩劫保密，赌AK金藤蔓",
        tier=1,
    ),

    # 4. 远古 × 控制炉 (7:3)
    TradeUpRecipeTemplate(
        recipe_id="ancient_control_7_3",
        name="远古×控制 7打3炉",
        category="regular_10", ratios_label="7:3",
        series_mix=[
            SeriesMixEntry("ancient",       7, "classified"),
            SeriesMixEntry("control",       3, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=["M4A1-S | Welcome to the Jungle", "AK-47 | Gold Arabesque"],
        risk_tags=["极高风险", "双目标", "高价值"], description="7件远古保密+3件控制保密，Welcome to Jungle + 金藤蔓",
        tier=1,
    ),

    # 5. 阿努比斯 × 画廊炉 (8:2)
    TradeUpRecipeTemplate(
        recipe_id="gallery_anubis_8_2",
        name="画廊×阿努比斯 8打2炉",
        category="regular_10", ratios_label="8:2",
        series_mix=[
            SeriesMixEntry("gallery_case",  8, "classified"),
            SeriesMixEntry("anubis",        2, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=["Eye of Horus", "Gallery Case 隐秘品产物"],
        risk_tags=["热门", "新收藏品", "中高风险"], description="8件画廊保密+2件阿努比斯保密，赌Horus",
        tier=1,
    ),

    # 6. 光谱 × 光谱2 (5:5)
    TradeUpRecipeTemplate(
        recipe_id="spectrum_spectrum2_5_5",
        name="光谱×光谱2 55炉",
        category="regular_10", ratios_label="5:5",
        series_mix=[
            SeriesMixEntry("spectrum_case",  5, "classified"),
            SeriesMixEntry("spectrum2_case", 5, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=[
            "AK-47 | Bloodsport",
            "AK-47 | Asiimov",
            "M4A1-S | Hyper Beast",
        ],
        risk_tags=["经典兄弟炉", "老牌稳定"], description="光谱系列双胞胎保密混炉",
        tier=2,
    ),

    # 7. 幻彩三兄弟炉 (4:3:3)
    TradeUpRecipeTemplate(
        recipe_id="chroma_triple_4_3_3",
        name="幻彩三兄弟 4:3:3炉",
        category="regular_10", ratios_label="4:3:3",
        series_mix=[
            SeriesMixEntry("chroma_case",   4, "classified"),
            SeriesMixEntry("chroma2_case",  3, "classified"),
            SeriesMixEntry("chroma3_case",  3, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=["Chroma 1/2/3 隐秘品产物 (按比例)"],
        risk_tags=["分散风险", "三混", "经典组合"], description="幻彩三兄弟4:3:3混炉，最大分散",
        tier=2,
    ),

    # 8. 伽玛双子炉 (5:5)
    TradeUpRecipeTemplate(
        recipe_id="gamma_gamma2_5_5",
        name="伽玛×伽玛2 55炉",
        category="regular_10", ratios_label="5:5",
        series_mix=[
            SeriesMixEntry("gamma_case",   5, "classified"),
            SeriesMixEntry("gamma2_case",  5, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=["Gamma 1/2 隐秘品产物 (按比例)"],
        risk_tags=["双子炉", "分散风险"], description="伽玛双胞胎保密混炉",
        tier=2,
    ),

    # 9. 命悬一线 × 地平线炉 (6:4)
    TradeUpRecipeTemplate(
        recipe_id="danger_zone_horizon_6_4",
        name="命悬一线×地平线 6打4炉",
        category="regular_10", ratios_label="6:4",
        series_mix=[
            SeriesMixEntry("danger_zone_case", 6, "classified"),
            SeriesMixEntry("horizon_case",     4, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=["Danger Zone 隐秘品(60%) + Horizon 隐秘品(40%)"],
        risk_tags=["混炉", "中等风险"], description="命悬一线为主混地平线保密",
        tier=2,
    ),

    # 10. 梦魇 × 反冲炉 (5:5)
    TradeUpRecipeTemplate(
        recipe_id="dreams_recoil_5_5",
        name="梦魇×反冲 55炉",
        category="regular_10", ratios_label="5:5",
        series_mix=[
            SeriesMixEntry("dreams_case",  5, "classified"),
            SeriesMixEntry("recoil_case",  5, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=["Dreams 隐秘品(50%) + Recoil 隐秘品(50%)"],
        risk_tags=["新品混炉", "中等风险"], description="新收藏品双子混炉",
        tier=2,
    ),

    # 11. 阿努比斯偷红炉 (9:1)
    TradeUpRecipeTemplate(
        recipe_id="anubis_steal_red_9_1",
        name="阿努比斯偷红 9打1炉",
        category="regular_10", ratios_label="9:1",
        series_mix=[
            SeriesMixEntry("anubis",  9, "classified"),
            SeriesMixEntry("ancient", 1, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=["阿努比斯隐秘品(90%) + 远古隐秘品(10%)"],
        risk_tags=["偷红", "高风险"], description="9件阿努比斯保密+1件远古保密，借远古提高上限",
        tier=1,
    ),

    # 12. 千瓦 × 变革炉 (5:5)
    TradeUpRecipeTemplate(
        recipe_id="kilowatt_revolution_5_5",
        name="千瓦×变革 55炉",
        category="regular_10", ratios_label="5:5",
        series_mix=[
            SeriesMixEntry("fever_case",      5, "classified"),
            SeriesMixEntry("revolution_case", 5, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=["千瓦隐秘品(50%) + 变革隐秘品(50%)"],
        risk_tags=["新品", "最新炉"], description="2024年新收藏品双子混炉",
        tier=1,
    ),

    # 13. 远古 × 浩劫 × 控制三神炉 (4:3:3)
    TradeUpRecipeTemplate(
        recipe_id="ancient_havoc_control_4_3_3",
        name="远古×浩劫×控制 三神炉",
        category="regular_10", ratios_label="4:3:3",
        series_mix=[
            SeriesMixEntry("ancient",  4, "classified"),
            SeriesMixEntry("havoc",    3, "classified"),
            SeriesMixEntry("control",  3, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=[
            "AWP 巨龙传说(40%)",
            "浩劫隐秘品(30%)",
            "AK 金藤蔓(30%)",
        ],
        risk_tags=["极高风险", "极高回报", "三神混"], description="三大经典收藏品4:3:3混炉，分散最高价值目标",
        tier=1,
    ),

    # 14. 老 Bravo 偷火蛇炉 (9:1)
    TradeUpRecipeTemplate(
        recipe_id="bravo_steal_fire_serpent_9_1",
        name="Bravo偷火蛇 9打1炉",
        category="regular_10", ratios_label="9:1",
        series_mix=[
            SeriesMixEntry("bravo_case", 9, "classified"),
            SeriesMixEntry("bravo_case", 1, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=["AK-47 | Fire Serpent (火蛇)"],
        risk_tags=["经典老炉", "火蛇", "极高回报"], description="Bravo Case 9+1混炉，目标AK火蛇",
        tier=3,
    ),

    # 15. eSports 2013 × Bravo (5:5)
    TradeUpRecipeTemplate(
        recipe_id="esports2013_bravo_5_5",
        name="eSports 2013×Bravo 55炉",
        category="regular_10", ratios_label="5:5",
        series_mix=[
            SeriesMixEntry("bravo_case",       5, "classified"),
            SeriesMixEntry("esports2013_case", 5, "classified"),
        ],
        input_rarity="classified", target_rarity="covert", stattrak=False,
        target_output_descriptions=["Bravo 隐秘品(50%) + eSports 2013 隐秘品(50%)"],
        risk_tags=["经典老炉", "传统路线"], description="老经典混炉，双目标",
        tier=3,
    ),
]


# ══════════════════════════════════════════════════════════════
# 配方管理器
# ══════════════════════════════════════════════════════════════

@dataclass
class ClassicRecipeManager:
    recipes: list[TradeUpRecipeTemplate] = field(default_factory=lambda: list(CLASSIC_RECIPES))

    def get_by_id(self, recipe_id: str) -> TradeUpRecipeTemplate | None:
        for r in self.recipes:
            if r.recipe_id == recipe_id:
                return r
        return None

    def get_by_category(self, category: str) -> list[TradeUpRecipeTemplate]:
        return [r for r in self.recipes if r.category == category]

    def get_by_tier(self, tier: int) -> list[TradeUpRecipeTemplate]:
        return [r for r in self.recipes if r.tier == tier]

    def get_by_ratio(self, ratio_label: str) -> list[TradeUpRecipeTemplate]:
        return [r for r in self.recipes if r.ratios_label == ratio_label]

    def all_recipes(self) -> list[TradeUpRecipeTemplate]:
        return self.recipes

    def get_all_series_ids(self) -> set[str]:
        """获取所有模板涉及的系列ID，用于数据采集"""
        ids: set[str] = set()
        for r in self.recipes:
            for m in r.series_mix:
                ids.add(m.series_id)
        return ids

    def get_all_collections_for_sync(self) -> list[str]:
        """获取所有需要同步数据的收藏品名称列表"""
        from app.data.cs2_series_registry import ALL_SERIES
        series_ids = self.get_all_series_ids()
        names = []
        for s in ALL_SERIES:
            if s.id in series_ids:
                names.append(s.english_name)
                names.append(s.chinese_name)
                names.extend(s.aliases)
        return list(set(names))
