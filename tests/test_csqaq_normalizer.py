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


def test_templates_from_csqaq_rows_derive_group_float_caps():
    rows = [
        {
            "id": 1,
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

