from app.data.sample_catalog import sample_catalog
from app.domain.enums import ContractKind, Rarity, SpecialKind
from app.domain.models import Catalog, Material, SkinTemplate
from app.domain.tradeup_rules import TradeUpRulesEngine
from dataclasses import replace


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


def test_souvenir_inputs_are_allowed_for_tradeup():
    catalog = sample_catalog()
    skin = next(item for item in catalog.skins if item.id == "kw_input_mp7_just_smile")
    souvenir = replace(skin, is_souvenir=True, stattrak_eligible=False)
    materials = [Material(skin=souvenir, float_value=0.08, buy_price=4.2) for _ in range(10)]
    engine = TradeUpRulesEngine(catalog)

    kind, outcomes = engine.calculate_outcomes(materials)

    assert kind == ContractKind.REGULAR
    assert outcomes


def test_special_covert_contract_uses_five_inputs():
    catalog = sample_catalog()
    skin = next(item for item in catalog.skins if item.id == "chroma_input_m4_dragon")
    materials = [Material(skin=skin, float_value=0.03, buy_price=185.0) for _ in range(5)]
    engine = TradeUpRulesEngine(catalog)

    kind, outcomes = engine.calculate_outcomes(materials)

    assert kind == ContractKind.SPECIAL_COVERT
    assert len(outcomes) == 2
    assert round(sum(outcome.probability for outcome in outcomes), 8) == 1.0


def test_souvenir_outputs_are_normalized_to_regular_results():
    input_skin = SkinTemplate(
        id="souvenir_input",
        market_hash_base="AK-47 | Test Input",
        collection="Test Collection",
        rarity=Rarity.RESTRICTED,
        min_float=0.0,
        max_float=1.0,
    )
    souvenir_output = SkinTemplate(
        id="souvenir_output",
        market_hash_base="M4A4 | Test Output",
        collection="Test Collection",
        rarity=Rarity.CLASSIFIED,
        min_float=0.0,
        max_float=1.0,
        is_souvenir=True,
        stattrak_eligible=False,
    )
    catalog = Catalog([input_skin, souvenir_output])
    materials = [Material(skin=input_skin, float_value=0.12, buy_price=1.0) for _ in range(9)]
    materials.append(Material(skin=replace(input_skin, is_souvenir=True), float_value=0.12, buy_price=1.0))

    _, outcomes = TradeUpRulesEngine(catalog).calculate_outcomes(materials)

    assert outcomes[0].market_hash_name == "M4A4 | Test Output (Minimal Wear)"
    assert outcomes[0].is_souvenir_result is False


def test_stattrak_covert_contract_excludes_glove_outputs():
    catalog = sample_catalog()
    input_skin = next(item for item in catalog.skins if item.id == "chroma_input_m4_dragon")
    glove = SkinTemplate(
        id="chroma_glove_test",
        market_hash_base="★ Specialist Gloves | Test",
        localized_name="手套 | Test",
        collection="Chroma Case",
        rarity=Rarity.EXTRAORDINARY,
        min_float=0.0,
        max_float=1.0,
        special_kind=SpecialKind.GLOVE,
    )
    catalog.skins.append(glove)
    materials = [
        Material(skin=input_skin, float_value=0.03, buy_price=185.0, stattrak=True)
        for _ in range(5)
    ]

    kind, outcomes = TradeUpRulesEngine(catalog).calculate_outcomes(materials)

    assert kind == ContractKind.SPECIAL_COVERT
    assert outcomes
    assert all(outcome.skin.special_kind == SpecialKind.KNIFE for outcome in outcomes)