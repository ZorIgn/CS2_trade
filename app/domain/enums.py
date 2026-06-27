from __future__ import annotations

from enum import Enum


class Rarity(str, Enum):
    CONSUMER = "consumer"
    INDUSTRIAL = "industrial"
    MIL_SPEC = "mil_spec"
    RESTRICTED = "restricted"
    CLASSIFIED = "classified"
    COVERT = "covert"
    EXTRAORDINARY = "extraordinary"


RARITY_ORDER = [
    Rarity.CONSUMER,
    Rarity.INDUSTRIAL,
    Rarity.MIL_SPEC,
    Rarity.RESTRICTED,
    Rarity.CLASSIFIED,
    Rarity.COVERT,
]

RARITY_CN = {
    Rarity.CONSUMER: "消费级",
    Rarity.INDUSTRIAL: "工业级",
    Rarity.MIL_SPEC: "军规级",
    Rarity.RESTRICTED: "受限",
    Rarity.CLASSIFIED: "保密",
    Rarity.COVERT: "隐秘",
    Rarity.EXTRAORDINARY: "非凡",
}

LOCALIZED_RARITY_MAP = {
    "消费级": Rarity.CONSUMER,
    "工业级": Rarity.INDUSTRIAL,
    "军规级": Rarity.MIL_SPEC,
    "受限": Rarity.RESTRICTED,
    "保密": Rarity.CLASSIFIED,
    "隐秘": Rarity.COVERT,
    "非凡": Rarity.EXTRAORDINARY,
    "违禁": Rarity.COVERT,
    "Consumer Grade": Rarity.CONSUMER,
    "Industrial Grade": Rarity.INDUSTRIAL,
    "Mil-Spec Grade": Rarity.MIL_SPEC,
    "Restricted": Rarity.RESTRICTED,
    "Classified": Rarity.CLASSIFIED,
    "Covert": Rarity.COVERT,
    "Extraordinary": Rarity.EXTRAORDINARY,
}


class ContractKind(str, Enum):
    REGULAR = "regular"
    SPECIAL_COVERT = "special_covert"


class Wear(str, Enum):
    FACTORY_NEW = "Factory New"
    MINIMAL_WEAR = "Minimal Wear"
    FIELD_TESTED = "Field-Tested"
    WELL_WORN = "Well-Worn"
    BATTLE_SCARRED = "Battle-Scarred"


WEAR_CN = {
    Wear.FACTORY_NEW: "崭新出厂",
    Wear.MINIMAL_WEAR: "略有磨损",
    Wear.FIELD_TESTED: "久经沙场",
    Wear.WELL_WORN: "破损不堪",
    Wear.BATTLE_SCARRED: "战痕累累",
}

WEAR_THRESHOLDS = [
    (Wear.FACTORY_NEW, 0.00, 0.07),
    (Wear.MINIMAL_WEAR, 0.07, 0.15),
    (Wear.FIELD_TESTED, 0.15, 0.38),
    (Wear.WELL_WORN, 0.38, 0.45),
    (Wear.BATTLE_SCARRED, 0.45, 1.00),
]


class RiskLevel(str, Enum):
    CONSERVATIVE = "conservative"
    BALANCED = "balanced"
    AGGRESSIVE = "aggressive"


class SpecialKind(str, Enum):
    NONE = "none"
    KNIFE = "knife"
    GLOVE = "glove"


def next_rarity(rarity: Rarity) -> Rarity | None:
    if rarity == Rarity.COVERT:
        return None
    try:
        index = RARITY_ORDER.index(rarity)
    except ValueError:
        return None
    if index + 1 >= len(RARITY_ORDER):
        return None
    return RARITY_ORDER[index + 1]


def previous_rarity(target: Rarity) -> Rarity | None:
    if target == Rarity.EXTRAORDINARY:
        return Rarity.COVERT
    try:
        index = RARITY_ORDER.index(target)
    except ValueError:
        return None
    if index == 0:
        return None
    return RARITY_ORDER[index - 1]


def wear_from_float(value: float) -> Wear:
    if value < 0:
        raise ValueError("Float value cannot be negative.")
    for wear, lower, upper in WEAR_THRESHOLDS:
        if lower <= value < upper or (wear == Wear.BATTLE_SCARRED and value <= upper):
            return wear
    return Wear.BATTLE_SCARRED


def distance_to_wear_boundary(value: float) -> float:
    boundaries = [0.07, 0.15, 0.38, 0.45]
    return min(abs(value - boundary) for boundary in boundaries)
