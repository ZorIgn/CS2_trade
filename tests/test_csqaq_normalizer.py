from app.domain.enums import Rarity, SpecialKind
from app.integrations.csqaq_normalizer import (
    quotes_from_csqaq_price_response,
    templates_from_csqaq_rows,
)


def test_quotes_from_csqaq_batch_price_response():
    payload = {
        "success": {
            "A": {
                "marketHashName": "AK-47 | Test (Factory New)",
                "buffSellPrice": 10.5,
                "buffSellNum": 7,
            }
        }
    }

    quotes = quotes_from_csqaq_price_response(payload, platform="buff")

    assert quotes["AK-47 | Test (Factory New)"].sell_price == 10.5
    assert quotes["AK-47 | Test (Factory New)"].sell_num == 7


def test_quotes_from_csqaq_nested_snake_case_price_response():
    payload = {
        "data": {
            "success": {
                "AK": {
                    "market_hash_name": "AK-47 | Test (Factory New)",
                    "buff_sell_price": 11.2,
                    "buff_sell_num": 8,
                    "buff_buy_price": 10.8,
                    "buff_buy_num": 3,
                }
            }
        }
    }

    quotes = quotes_from_csqaq_price_response(payload, platform="buff")

    quote = quotes["AK-47 | Test (Factory New)"]
    assert quote.sell_price == 11.2
    assert quote.sell_num == 8
    assert quote.buy_price == 10.8
    assert quote.buy_num == 3


def test_templates_from_csqaq_rows_derive_group_float_caps():
    rows = [
        {
            "id": 1,
            "name": "AK-47 | 测试 (崭新出厂)",
            "img": "https://example.test/a.png",
            "market_hash_name": "AK-47 | Test (Factory New)",
            "group_hash_name": "AK-47 | Test",
            "min_float": 0.0,
            "max_float": 0.07,
            "rarity_localized_name": "隐秘",
            "type_localized_name": "步枪",
            "container": [{"container": "Demo Case"}],
        },
        {
            "id": 2,
            "name": "AK-47 | 测试 (久经沙场)",
            "market_hash_name": "AK-47 | Test (Field-Tested)",
            "group_hash_name": "AK-47 | Test",
            "min_float": 0.15,
            "max_float": 0.38,
            "rarity_localized_name": "隐秘",
            "type_localized_name": "步枪",
            "container": [{"container": "Demo Case"}],
        },
    ]

    templates = templates_from_csqaq_rows(rows)

    assert len(templates) == 1
    assert templates[0].min_float == 0.0
    assert templates[0].max_float == 0.38
    assert templates[0].localized_name == "AK-47 | 测试"
    assert templates[0].image_url == "https://example.test/a.png"


def test_templates_expand_all_container_memberships():
    rows = [
        {
            "id": 1,
            "name": "AK-47 | 测试 (崭新出厂)",
            "market_hash_name": "AK-47 | Test (Factory New)",
            "group_hash_name": "AK-47 | Test",
            "min_float": 0.0,
            "max_float": 0.07,
            "rarity_localized_name": "隐秘",
            "type_localized_name": "步枪",
            "container": [
                {"id": 10, "name": "A 收藏品", "container": "A Collection"},
                {"id": 11, "name": "B 收藏品", "container": "B Collection"},
            ],
        },
    ]

    templates = templates_from_csqaq_rows(rows)

    assert sorted(template.collection for template in templates) == ["A 收藏品", "B 收藏品"]


def test_souvenir_template_preserves_market_prefix():
    rows = [
        {
            "id": 3,
            "name": "纪念品 AK-47 | 测试 (崭新出厂)",
            "market_hash_name": "Souvenir AK-47 | Test (Factory New)",
            "group_hash_name": "AK-47 | Test",
            "min_float": 0.0,
            "max_float": 0.07,
            "rarity_localized_name": "隐秘",
            "type_localized_name": "步枪",
            "container": [{"container": "Demo Collection"}],
        },
    ]

    templates = templates_from_csqaq_rows(rows)

    assert len(templates) == 1
    assert templates[0].is_souvenir is True
    assert templates[0].market_hash_name().startswith("Souvenir ")


def test_templates_detect_chinese_glove_special_kind():
    rows = [
        {
            "id": 4,
            "name": "专业手套 | 测试 (崭新出厂)",
            "market_hash_name": "★ Specialist Gloves | Test (Factory New)",
            "group_hash_name": "★ Specialist Gloves | Test",
            "min_float": 0.0,
            "max_float": 1.0,
            "rarity_localized_name": "非凡",
            "type_localized_name": "手套",
            "container": [{"container": "Demo Case"}],
        },
    ]

    templates = templates_from_csqaq_rows(rows)

    assert templates[0].rarity == Rarity.EXTRAORDINARY
    assert templates[0].special_kind == SpecialKind.GLOVE


def test_templates_detect_chinese_knife_special_kind():
    rows = [
        {
            "id": 5,
            "name": "爪子刀 | 测试 (崭新出厂)",
            "market_hash_name": "★ Karambit | Test (Factory New)",
            "group_hash_name": "★ Karambit | Test",
            "min_float": 0.0,
            "max_float": 0.08,
            "rarity_localized_name": "非凡",
            "type_localized_name": "刀",
            "container": [{"container": "Demo Case"}],
        },
    ]

    templates = templates_from_csqaq_rows(rows)

    assert templates[0].rarity == Rarity.EXTRAORDINARY
    assert templates[0].special_kind == SpecialKind.KNIFE