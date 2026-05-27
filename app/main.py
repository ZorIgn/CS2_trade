from __future__ import annotations

from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api_schemas import (
    CSQAQCredentialTestRequest,
    CSQAQCredentials,
    CSQAQSyncContainerRequest,
    CSQAQSyncContainersRequest,
    CSQAQSyncHistoriesRequest,
    EvaluationRequest,
    RecommendationRequest,
)
from app.domain.models import Material, RecommendationPreferences
from app.integrations.csqaq import CSQAQClient, CSQAQClientError
from app.integrations.csqaq_normalizer import quotes_from_csqaq_price_response
from app.serializers import evaluation_to_dict
from app.services.bootstrap import container
from app.services.csqaq_sync import CSQAQSyncService

app = FastAPI(title="CS Trade API", version="0.1.0")
WEB_DIR = Path(__file__).resolve().parent / "web"
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


def _client_from_credentials(credentials: CSQAQCredentials | None = None) -> CSQAQClient:
    token = (
        credentials.api_key.get_secret_value()
        if credentials is not None
        else container.settings.csqaq_api_token
    )
    return CSQAQClient(
        api_token=token,
        base_url=container.settings.csqaq_base_url,
    )


def _sync_service_from_credentials(credentials: CSQAQCredentials | None = None) -> CSQAQSyncService:
    return CSQAQSyncService(
        container.settings,
        api_token=credentials.api_key.get_secret_value() if credentials else None,
        whitelist_ip=credentials.whitelist_ip if credentials else None,
    )


def _csqaq_error_payload(exc: CSQAQClientError, whitelist_ip: str | None = None) -> dict:
    reported_ip = exc.reported_environment_ip
    return {
        "ok": False,
        "error": exc.message,
        "status_code": exc.status_code,
        "expected_whitelist_ip": whitelist_ip or container.settings.csqaq_whitelist_ip,
        "reported_environment_ip": reported_ip,
        "ip_matches": bool(whitelist_ip and reported_ip and whitelist_ip == reported_ip),
    }


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/")
def web_app() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/catalog")
def get_catalog() -> dict:
    return {
        "skins": [
            {
                "id": skin.id,
                "source_good_id": skin.source_good_id,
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


@app.get("/api/catalog/sample")
def get_sample_catalog() -> dict:
    return get_catalog()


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
    client = _client_from_credentials()
    try:
        data = await client.get_prices_by_market_hash_name(market_hash_names)
    except (CSQAQClientError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"data": data}


@app.post("/api/csqaq/prices/normalized")
async def csqaq_prices_normalized(
    market_hash_names: list[str], platform: str = "buff"
) -> dict:
    client = _client_from_credentials()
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
async def csqaq_bind_local_ip(credentials: CSQAQCredentials | None = None) -> dict:
    client = _client_from_credentials(credentials)
    try:
        data = await client.bind_local_ip()
    except CSQAQClientError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"data": data}


@app.post("/api/csqaq/credentials/test")
async def csqaq_test_credentials(request: CSQAQCredentialTestRequest) -> dict:
    client = _client_from_credentials(request.credentials)
    try:
        data = await client.get_prices_by_market_hash_name([request.sample_market_hash_name])
    except CSQAQClientError as exc:
        whitelist_ip = request.credentials.whitelist_ip if request.credentials else None
        return _csqaq_error_payload(exc, whitelist_ip)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": True,
        "expected_whitelist_ip": (
            request.credentials.whitelist_ip
            if request.credentials
            else container.settings.csqaq_whitelist_ip
        ),
        "sample_market_hash_name": request.sample_market_hash_name,
        "data_keys": list(data.keys()) if isinstance(data, dict) else [],
    }


@app.post("/api/csqaq/sync/container")
async def csqaq_sync_container(request: CSQAQSyncContainerRequest) -> dict:
    service = _sync_service_from_credentials(request.credentials)
    try:
        summary = await service.sync_container(
            request.container_id,
            platform=request.platform,
            detail_limit=request.detail_limit,
        )
    except CSQAQClientError as exc:
        whitelist_ip = request.credentials.whitelist_ip if request.credentials else None
        return _csqaq_error_payload(exc, whitelist_ip)
    container.reload_market_data()
    return {"ok": True, "summary": summary.__dict__}


@app.post("/api/csqaq/sync/containers")
async def csqaq_sync_containers(request: CSQAQSyncContainersRequest) -> dict:
    service = _sync_service_from_credentials(request.credentials)
    try:
        summary = await service.sync_containers(
            platform=request.platform,
            container_limit=request.container_limit,
            detail_limit=request.detail_limit,
        )
    except CSQAQClientError as exc:
        whitelist_ip = request.credentials.whitelist_ip if request.credentials else None
        return _csqaq_error_payload(exc, whitelist_ip)
    container.reload_market_data()
    return {"ok": True, "summary": summary.__dict__}


@app.post("/api/csqaq/sync/histories")
async def csqaq_sync_histories(request: CSQAQSyncHistoriesRequest) -> dict:
    service = _sync_service_from_credentials(request.credentials)
    try:
        saved = await service.sync_histories(
            platform=request.platform,
            limit=request.limit,
            period=request.period,
        )
    except CSQAQClientError as exc:
        whitelist_ip = request.credentials.whitelist_ip if request.credentials else None
        return _csqaq_error_payload(exc, whitelist_ip)
    return {"ok": True, "history_rows": saved}
