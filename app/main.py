from __future__ import annotations

from fastapi import FastAPI, HTTPException

from app.api_schemas import EvaluationRequest, RecommendationRequest
from app.domain.models import Material, RecommendationPreferences
from app.integrations.csqaq import CSQAQClient, CSQAQClientError
from app.integrations.csqaq_normalizer import quotes_from_csqaq_price_response
from app.serializers import evaluation_to_dict
from app.services.bootstrap import container

app = FastAPI(title="CS Trade API", version="0.1.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/api/catalog/sample")
def get_sample_catalog() -> dict:
    return {
        "skins": [
            {
                "id": skin.id,
                "market_hash_base": skin.market_hash_base,
                "collection": skin.collection,
                "rarity": skin.rarity.value,
                "min_float": skin.min_float,
                "max_float": skin.max_float,
                "special_kind": skin.special_kind.value,
            }
            for skin in container.catalog.skins
        ],
        "quotes": list(container.quotes.keys()),
    }


@app.get("/api/storage/summary")
def storage_summary() -> dict:
    catalog = container.store.load_catalog()
    quotes = container.store.load_latest_quotes(container.settings.default_platform)
    return {
        "db_path": container.settings.sqlite_db_path,
        "skins": len(catalog.skins),
        "collections": len(catalog.collections()) if catalog.skins else 0,
        "latest_quotes": len(quotes),
        "using_live_catalog": bool(catalog.skins),
        "using_live_quotes": bool(quotes),
        "predictor": type(container.predictor).__name__,
    }


@app.post("/api/recommendations/search")
def search_recommendations(request: RecommendationRequest) -> dict:
    preferences = RecommendationPreferences(**request.model_dump())
    results = container.recommender.recommend(preferences, container.quotes)
    return {"count": len(results), "items": [evaluation_to_dict(item) for item in results]}


@app.post("/api/recipes/evaluate")
def evaluate_recipe(request: EvaluationRequest) -> dict:
    skins = {skin.id: skin for skin in container.catalog.skins}
    materials: list[Material] = []
    for item in request.materials:
        skin = skins.get(item.skin_id)
        if skin is None:
            raise HTTPException(status_code=404, detail=f"Unknown skin_id: {item.skin_id}")
        materials.append(
            Material(
                skin=skin,
                float_value=item.float_value,
                buy_price=item.buy_price,
                platform=item.platform,
                stattrak=item.stattrak,
                liquidity=item.liquidity,
            )
        )
    try:
        evaluation = container.evaluator.evaluate(
            request.recipe_id,
            materials,
            container.quotes,
            risk_level=request.risk_level,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return evaluation_to_dict(evaluation)


@app.get("/api/csqaq/good-id")
async def csqaq_good_id(search: str, page_index: int = 1, page_size: int = 20) -> dict:
    client = CSQAQClient(
        api_token=container.settings.csqaq_api_token,
        base_url=container.settings.csqaq_base_url,
    )
    try:
        data = await client.get_good_id(search, page_index=page_index, page_size=page_size)
    except CSQAQClientError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"data": data}


@app.post("/api/csqaq/prices")
async def csqaq_prices(market_hash_names: list[str]) -> dict:
    client = CSQAQClient(
        api_token=container.settings.csqaq_api_token,
        base_url=container.settings.csqaq_base_url,
    )
    try:
        data = await client.get_prices_by_market_hash_name(market_hash_names)
    except (CSQAQClientError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"data": data}


@app.post("/api/csqaq/prices/normalized")
async def csqaq_prices_normalized(
    market_hash_names: list[str], platform: str = "buff"
) -> dict:
    client = CSQAQClient(
        api_token=container.settings.csqaq_api_token,
        base_url=container.settings.csqaq_base_url,
    )
    try:
        data = await client.get_prices_by_market_hash_name(market_hash_names)
    except (CSQAQClientError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    quotes = quotes_from_csqaq_price_response(data, platform=platform)
    return {
        "count": len(quotes),
        "items": [
            {
                "market_hash_name": quote.market_hash_name,
                "platform": quote.platform,
                "sell_price": quote.sell_price,
                "sell_num": quote.sell_num,
                "buy_price": quote.buy_price,
                "buy_num": quote.buy_num,
                "turnover_7d": quote.turnover_7d,
            }
            for quote in quotes.values()
        ],
    }


@app.post("/api/csqaq/bind-local-ip")
async def csqaq_bind_local_ip() -> dict:
    client = CSQAQClient(
        api_token=container.settings.csqaq_api_token,
        base_url=container.settings.csqaq_base_url,
    )
    try:
        data = await client.bind_local_ip()
    except CSQAQClientError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"data": data}
