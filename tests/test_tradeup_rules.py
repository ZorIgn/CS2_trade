from app.data.sample_catalog import sample_catalog
from app.domain.enums import ContractKind
from app.domain.models import Material
from app.domain.tradeup_rules import TradeUpRulesEngine


def test_regular_tradeup_uses_normalized_float_formula():
    catalog = sample_catalog()
    skin = next(item for item in catalog.skins if item.id == "kw_input_mp7_just_smile")
    materials = [Material(skin=skin, float_value=0.08, buy_price=4.2) for _ in range(10)]
    engine = TradeUpRulesEngine(catalog)

    kind, outcomes = engine.calculate_outcomes(materials)

    assert kind == ContractKind.REGULAR
    assert len(outcomes) == 3
    assert round(sum(outcome.probability for outcome in outcomes), 8) == 1.0
    for outcome in outcomes:
        expected = outcome.skin.min_float + 0.08 * (outcome.skin.max_float - outcome.skin.min_float)
        assert abs(outcome.output_float - expected) < 1e-9


def test_special_covert_contract_uses_five_inputs():
    catalog = sample_catalog()
    skin = next(item for item in catalog.skins if item.id == "chroma_input_m4_dragon")
    materials = [Material(skin=skin, float_value=0.03, buy_price=185.0) for _ in range(5)]
    engine = TradeUpRulesEngine(catalog)

    kind, outcomes = engine.calculate_outcomes(materials)

    assert kind == ContractKind.SPECIAL_COVERT
    assert len(outcomes) == 2
    assert round(sum(outcome.probability for outcome in outcomes), 8) == 1.0

