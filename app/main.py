"""CS Trade 炼金算法交易评估平台 - FastAPI 入口"""

from __future__ import annotations

import asyncio
import base64
import json
import re
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api_schemas import (
    CSQAQConnectionTestRequest,
    CSQAQContainerLoadRequest,
    CSQAQSyncContainerRequest,
    CSQAQSyncContainersRequest,
    CSQAQSyncHistoriesRequest,
    CSQAQSyncPricesRequest,
    CSQAQSyncTemplatesRequest,
    EvaluateWithFetchRequest,
    EvaluationRequest,
    MarketOpportunityRequest,
    PriceFetchRequest,
    RecommendationRequest,
    SkinSearchRequest,
)
from app.data.tradeup_filters import is_tradeup_template_like
from app.domain.classic_recipes import ClassicRecipeManager
from app.domain.enums import ContractKind, Rarity, RiskLevel, Wear, WEAR_THRESHOLDS, previous_rarity, wear_from_float
from app.domain.models import MarketQuote, Material, PriceHistory, RecommendationPreferences
from app.integrations.csqaq import CSQAQClientError
from app.integrations.csqaq_normalizer import (
    BEST_PLATFORM_VALUES,
    PLATFORM_ORDER,
    quotes_from_csqaq_price_response,
    quotes_from_good_infos,
)
from app.serializers import evaluation_to_dict
from app.services.bootstrap import container

app = FastAPI(title="CS Trade API", version="0.3.0")
WEB_DIR = Path(__file__).resolve().parent / "web"
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")

# ── 后台配置 ──────────────────────────────────────────────────

_AUTO_BIND_SEC = 60
_AUTO_SYNC_SEC = 15 * 60
_auto_bind_task: asyncio.Task | None = None
_auto_sync_task: asyncio.Task | None = None
_last_bind_result: str | None = None
_last_bind_error: str | None = None
_last_sync_result: str | None = None
_last_sync_error: str | None = None
_last_model_result: str | None = None
_last_model_error: str | None = None


def _client():
    return container.csqaq_client


def _sync():
    return container.csqaq_sync


def _price_platform_key(platform: str | None) -> str:
    return (platform or container.settings.default_platform or "buff").lower()


def _is_best_price_platform(platform: str | None) -> bool:
    return _price_platform_key(platform) in BEST_PLATFORM_VALUES


def _quote_rank(q: MarketQuote) -> tuple[float, int]:
    platform_rank = PLATFORM_ORDER.index(q.platform) if q.platform in PLATFORM_ORDER else len(PLATFORM_ORDER)
    return (q.sell_price if q.sell_price > 0 else float("inf"), platform_rank)


def _load_latest_quotes_for_price_request(platform: str | None) -> dict[str, MarketQuote]:
    platform_key = _price_platform_key(platform)
    if platform_key not in BEST_PLATFORM_VALUES:
        return container.store.load_latest_quotes(platform_key)
    merged: dict[str, MarketQuote] = {}
    for item_platform in PLATFORM_ORDER:
        for name, quote in container.store.load_latest_quotes(item_platform).items():
            if quote.sell_price <= 0:
                continue
            if name not in merged or _quote_rank(quote) < _quote_rank(merged[name]):
                merged[name] = quote
    return merged


def _csqaq_platform_code(platform: str | None) -> int:
    return {
        "buff": 1,
        "yyyp": 2,
        "steam": 3,
        "c5": 4,
        "igxe": 5,
        "eco": 6,
    }.get(_price_platform_key(platform), 1)


def _history_platform_for_quote(market_hash_name: str, requested_platform: str | None) -> str:
    if not _is_best_price_platform(requested_platform):
        return _price_platform_key(requested_platform)
    quote = container.quotes.get(market_hash_name)
    if quote and quote.platform in PLATFORM_ORDER:
        return quote.platform
    return _price_platform_key(container.settings.default_platform)


# ── 生命周期 ──────────────────────────────────────────────────

@app.on_event("startup")
async def _startup():
    global _auto_bind_task, _auto_sync_task
    if container.settings.csqaq_api_token and _auto_bind_task is None:
        _auto_bind_task = asyncio.create_task(_bind_loop())
    if container.settings.csqaq_api_token and _auto_sync_task is None:
        _auto_sync_task = asyncio.create_task(_sync_loop())


@app.on_event("shutdown")
async def _shutdown():
    global _auto_bind_task, _auto_sync_task
    for t in [_auto_bind_task, _auto_sync_task]:
        if t:
            t.cancel()
    _auto_bind_task = _auto_sync_task = None
    await _client().aclose()


async def _bind_loop():
    global _last_bind_error, _last_bind_result
    while True:
        try:
            _last_bind_result = str(await _client().ensure_bound(force=True))
            _last_bind_error = None
        except Exception as e:
            _last_bind_error = str(e)
        await asyncio.sleep(_AUTO_BIND_SEC)


async def _sync_loop():
    await asyncio.sleep(2)
    while True:
        await _sync_once()
        await asyncio.sleep(_AUTO_SYNC_SEC)


async def _sync_once():
    global _last_sync_error, _last_sync_result
    try:
        svc = _sync()
        if not container.store.list_containers(limit=1):
            s = await svc.sync_container_index(bind_ip_first=True)
            _last_sync_result = f"收藏品索引：{s.containers}"
        if container.store.count_good_index() == 0:
            try:
                s = await svc.sync_good_index(bind_ip_first=False)
                _last_sync_result = f"{_last_sync_result or ''}；饰品ID：{s.good_index}"
            except Exception as e:
                _last_sync_result = f"{_last_sync_result or ''}；ID稍后重试：{e}"
        if container.store.load_catalog().skins:
            saved = await svc.refresh_cached_prices(container.settings.default_platform, limit=500, bind_ip_first=True)
            _last_sync_result = f"刷新报价：{saved}"
        try:
            await svc.sync_histories(container.settings.default_platform, limit=30, period="90", bind_ip_first=False)
        except Exception:
            pass
        container.reload_market_data()
        await _maybe_train()
        _last_sync_error = None
    except Exception as e:
        _last_sync_error = str(e)


async def _maybe_train():
    global _last_model_error, _last_model_result
    if getattr(container.predictor, "bundle", None) is not None:
        return
    rows = container.store.count_history_rows(container.settings.default_platform)
    if rows < 80:
        _last_model_result = f"样本不足 {rows}/80"
        return
    try:
        from app.ml.training import train_t7_quantile_model
        s = await asyncio.to_thread(train_t7_quantile_model, db_path=container.settings.sqlite_db_path,
                                     model_path=container.settings.t7_model_path,
                                     platform=container.settings.default_platform, min_rows=80)
        container.reload_market_data()
        _last_model_result = (
            f"模型已训练：raw_rows={s.raw_history_rows}, "
            f"feature_rows={s.feature_rows}, symbols={s.feature_symbols}"
        )
        _last_model_error = None
    except Exception as e:
        _last_model_error = str(e)


def _csqaq_error(exc: CSQAQClientError) -> dict:
    ip = exc.reported_environment_ip
    exp = container.settings.csqaq_whitelist_ip
    return {"ok": False, "error": exc.message, "status_code": exc.status_code,
            "expected_whitelist_ip": exp, "reported_environment_ip": ip,
            "ip_matches": bool(exp and ip and exp == ip)}


# ── 基础端点 ──────────────────────────────────────────────────

@app.get("/health")
def health(): return {"status": "ok"}

@app.get("/")
def web_app(): return FileResponse(WEB_DIR / "index.html")


@app.get("/api/catalog")
def get_catalog() -> dict[str, Any]:
    return {
        "skins": [{
            "id": s.id, "source_good_id": s.source_good_id,
            "market_hash_base": s.market_hash_base, "localized_name": s.localized_name,
            "image_url": s.image_url, "collection": s.collection,
            "rarity": s.rarity.value, "min_float": s.min_float, "max_float": s.max_float,
            "special_kind": s.special_kind.value,
        } for s in container.catalog.skins],
        "quotes": list(container.quotes.keys()),
    }


# ── 市场数据 ──────────────────────────────────────────────────

@app.get("/api/market/series")
def list_series():
    """返回全部可炼金系列 (case + collection)"""
    from app.data.cs2_series_registry import ALL_SERIES
    return {"items": [{
        "id": s.id, "english_name": s.english_name, "chinese_name": s.chinese_name,
        "type": s.type, "release_group": s.release_group, "priority_tier": s.priority_tier,
        "tradeup_enabled": s.tradeup_enabled, "aliases": s.aliases, "notes": s.notes,
    } for s in ALL_SERIES]}


def _norm_text(value: str | None) -> str:
    text = (value or "").lower()
    aliases = {
        "asiimov": "二西莫夫",
        "asii": "二西莫夫",
        "neo noir": "黑色魅影",
        "neonoir": "黑色魅影",
        "bloodsport": "血腥运动",
        "redline": "红线",
        "hyper beast": "暴怒野兽",
        "dragon lore": "巨龙传说",
    }
    text = aliases.get(text.strip(), text)
    text = re.sub(r"\((factory new|minimal wear|field-tested|well-worn|battle-scarred)\)", "", text)
    text = re.sub(r"(崭新出厂|略有磨损|久经沙场|破损不堪|战痕累累)", "", text)
    text = re.sub(r"[™★|（）()\[\]·\s_\\/\-:：]+", "", text)
    return text


def _skin_search_score(skin, query: str) -> float:
    if not query:
        return 1.0
    q = _norm_text(query)
    haystacks = [
        _norm_text(skin.localized_name),
        _norm_text(skin.market_hash_base),
        _norm_text(f"{skin.localized_name or ''}{skin.market_hash_base or ''}{skin.collection or ''}"),
    ]
    if any(q and h == q for h in haystacks):
        return 3.0
    if any(q and h.startswith(q) for h in haystacks):
        return 2.0
    if any(q and q in h for h in haystacks):
        return 1.4
    return max((SequenceMatcher(None, q, h).ratio() for h in haystacks if h), default=0.0)


def _is_recipe_material_skin(skin) -> bool:
    return is_tradeup_template_like(skin)


def _collection_matches(collection: str | None, series_filter: str) -> bool:
    if not series_filter:
        return True
    left = _norm_text(collection)
    right = _norm_text(series_filter)
    if left == right or right in left or left in right:
        return True
    try:
        from app.data.cs2_series_registry import ALL_SERIES
        for item in ALL_SERIES:
            names = [item.chinese_name, item.english_name, *item.aliases]
            if any(_norm_text(name) == right for name in names):
                return any(_norm_text(name) == left for name in names)
    except Exception:
        return False
    return False


def _skin_to_search_item(skin) -> dict[str, Any]:
    return {
        "id": skin.id,
        "market_hash_base": skin.market_hash_base,
        "localized_name": skin.localized_name,
        "image_url": skin.image_url,
        "collection": skin.collection,
        "rarity": skin.rarity.value,
        "min_float": skin.min_float,
        "max_float": skin.max_float,
        "stattrak_eligible": skin.stattrak_eligible,
        "is_souvenir": skin.is_souvenir,
        "source": "local",
    }


@app.post("/api/market/items/search")
async def search_market_items(request: Request):
    """搜索可加入配方的饰品"""
    req: dict = await request.json()
    query = (req.get("q") or "").strip()
    series_filter = (req.get("series") or "").strip()
    rarity_filter = (req.get("rarity") or "").strip()
    limit = min(req.get("limit", 40), 200)

    scored: list[tuple[float, Any]] = []
    for s in container.catalog.skins:
        if not _is_recipe_material_skin(s):
            continue
        score = _skin_search_score(s, query)
        if query and score < 0.42:
            continue
        if not _collection_matches(s.collection, series_filter):
            continue
        if rarity_filter and rarity_filter != s.rarity.value:
            continue
        scored.append((score, s))

    scored.sort(key=lambda row: (-row[0], row[1].collection, row[1].market_hash_base))
    results: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for _, skin in scored:
        key = (_norm_text(skin.localized_name or skin.market_hash_base), skin.collection)
        if key in seen:
            continue
        seen.add(key)
        results.append(_skin_to_search_item(skin))
        if len(results) >= limit:
            break

    live_used = False
    if query and len(results) < min(limit, 12) and container.settings.csqaq_api_token:
        live_rows: list[dict[str, Any]] = []
        try:
            suggest = await _client().search_suggest(query)
            if isinstance(suggest, list):
                live_rows.extend(item for item in suggest if isinstance(item, dict))
        except CSQAQClientError:
            pass
        try:
            found = await _client().get_good_id(query, page_index=1, page_size=50)
            if isinstance(found, dict):
                data = found.get("data", found)
                rows = data.get("data", data) if isinstance(data, dict) else {}
                if isinstance(rows, dict):
                    live_rows.extend(item for item in rows.values() if isinstance(item, dict))
        except CSQAQClientError:
            pass

        if live_rows:
            live_used = True
            local_by_base: dict[str, Any] = {}
            for s in container.catalog.skins:
                if not _is_recipe_material_skin(s):
                    continue
                local_by_base[_norm_text(s.market_hash_base)] = s
                local_by_base[_norm_text(s.localized_name)] = s
            local_by_base = {
                key: value
                for key, value in local_by_base.items()
                if key
            }
            for row in live_rows:
                market_hash = row.get("market_hash_name") or row.get("marketHashName") or row.get("value") or ""
                localized = row.get("name") or row.get("localized_name") or row.get("value") or ""
                base = re.sub(r"\s+\((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)$", "", market_hash)
                localized_base = re.sub(r"\s*[（(](崭新出厂|略有磨损|久经沙场|破损不堪|战痕累累)[）)]$", "", localized)
                skin = local_by_base.get(_norm_text(base)) or local_by_base.get(_norm_text(localized_base))
                if skin is None:
                    continue
                if series_filter and not _collection_matches(skin.collection, series_filter):
                    continue
                if rarity_filter and rarity_filter != skin.rarity.value:
                    continue
                key = (_norm_text(skin.localized_name or skin.market_hash_base), skin.collection)
                if key in seen:
                    continue
                seen.add(key)
                item = _skin_to_search_item(skin)
                item["source"] = "csqaq+local"
                results.append(item)
                if len(results) >= limit:
                    break

    return {"items": results, "total": len(results), "live_used": live_used}


@app.get("/api/recipes/templates")
def list_recipe_templates():
    """返回经典炉子模板"""
    from app.domain.classic_recipes import ClassicRecipeManager
    mgr = ClassicRecipeManager()
    return {
        "count": len(mgr.all_recipes()),
        "items": [{
            "recipe_id": r.recipe_id, "name": r.name, "category": r.category,
            "ratios_label": r.ratios_label,
            "series_mix": [{"series_id": m.series_id, "ratio": m.ratio, "input_rarity": m.input_rarity} for m in r.series_mix],
            "input_rarity": r.input_rarity, "target_rarity": r.target_rarity,
            "stattrak": r.stattrak, "target_output_descriptions": r.target_output_descriptions,
            "risk_tags": r.risk_tags, "description": r.description, "tier": r.tier,
        } for r in mgr.all_recipes()],
    }


@app.get("/api/market/goods")
def list_market_goods(limit: int | None = 200): return {"items": container.store.list_market_goods(limit=limit)}

@app.get("/api/market/good-index")
async def list_good_index(query: str | None = None, limit: int = 100):
    items = container.store.list_good_index(query=query, limit=limit)
    src = "cache"
    if query and not items and container.settings.csqaq_api_token:
        try:
            await _sync().search_good_index(query, page_size=min(max(limit, 1), 500))
            items = container.store.list_good_index(query=query, limit=limit)
            src = "csqaq"
        except CSQAQClientError:
            src = "cache"
    return {"count": len(items), "total_cached": container.store.count_good_index(), "source": src, "items": items}

@app.get("/api/market/containers")
async def list_containers(limit: int | None = None):
    items = container.store.list_containers(limit=limit)
    src = "cache"
    if not items and container.settings.csqaq_api_token:
        try:
            await _sync().sync_container_index(bind_ip_first=True)
            items = container.store.list_containers(limit=limit)
            src = "csqaq"
        except CSQAQClientError:
            src = "cache"
    return {"count": len(items), "source": src, "items": items}

@app.get("/api/market/containers/{cid}/items")
async def list_container_items(cid: int):
    if container.store.get_container(cid) is None and container.settings.csqaq_api_token:
        await _sync().sync_container_index(bind_ip_first=True)
    row = container.store.get_container(cid)
    if row is None:
        raise HTTPException(404, f"Unknown container_id: {cid}")
    items = container.store.list_container_items(cid)
    src = "cache"
    if not items and container.settings.csqaq_api_token:
        try:
            await _sync().sync_container_items(cid, bind_ip_first=True)
            items = container.store.list_container_items(cid)
            src = "csqaq"
        except CSQAQClientError as e:
            return {"container": row, "count": 0, "source": "cache", "warning": e.message, "items": []}
    return {"container": row, "count": len(items), "source": src, "items": items}

@app.post("/api/market/containers/{cid}/load")
async def load_container(cid: int, req: CSQAQContainerLoadRequest):
    row = container.store.get_container(cid)
    s = await _sync().sync_container(cid, platform=req.platform, detail_limit=req.detail_limit,
                                      bind_ip_first=True, collection_name=row["name"] if row else None)
    container.reload_market_data()
    return {"ok": True, "summary": s.__dict__}


# ── 存储与管理 ────────────────────────────────────────────────

@app.get("/api/storage/summary")
def storage_summary():
    cat = container.store.load_catalog()
    quotes = container.store.load_latest_quotes(container.settings.default_platform)
    return {
        "db_path": container.settings.sqlite_db_path,
        "skins": len(cat.skins), "collections": len(cat.collections()) if cat.skins else 0,
        "latest_quotes": len(quotes), "good_index": container.store.count_good_index(),
        "containers": len(container.store.list_containers()),
        "using_live_catalog": bool(cat.skins), "using_live_quotes": bool(quotes),
        "predictor": type(container.predictor).__name__,
        "model_loaded": bool(getattr(container.predictor, "bundle", None)),
        "history_rows": container.store.count_history_rows(container.settings.default_platform),
        "token_configured": bool(container.settings.csqaq_api_token),
        "last_bind_result": _last_bind_result or _client().last_bind_message,
        "last_bind_error": _last_bind_error or _client().last_bind_error,
        "last_sync_result": _last_sync_result, "last_sync_error": _last_sync_error,
        "last_model_result": _last_model_result, "last_model_error": _last_model_error,
    }


@app.post("/api/model/train")
async def train_now():
    await _maybe_train()
    return {"ok": _last_model_error is None,
            "model_loaded": bool(getattr(container.predictor, "bundle", None)),
            "last_model_result": _last_model_result, "last_model_error": _last_model_error}


# ── 配方推荐 ──────────────────────────────────────────────────

@app.post("/api/recommendations/search")
async def search_recommendations(req: RecommendationRequest):
    payload = req.model_dump()
    col = payload.pop("collection", None)
    cid = payload.pop("container_id", None)
    if cid is not None:
        try:
            col = await _load_container_for_reco(cid, platform=req.platform)
        except CSQAQClientError as e:
            raise HTTPException(400, e.message)
    prefs = RecommendationPreferences(**payload, collection=col)
    quote_book = _recommendation_quote_book(req, col)
    results = container.recommender.recommend(prefs, quote_book)
    if not results and container.settings.csqaq_api_token:
        try:
            await asyncio.wait_for(_refresh_recommendation_quotes(req, col), timeout=8)
            quote_book = _recommendation_quote_book(req, col)
            results = container.recommender.recommend(prefs, quote_book)
        except Exception:
            pass
    return {"count": len(results), "items": [evaluation_to_dict(r) for r in results]}


async def _load_container_for_reco(cid: int, *, platform: str) -> str | None:
    svc = _sync()
    if container.store.get_container(cid) is None:
        await svc.sync_container_index(bind_ip_first=True)
    row = container.store.get_container(cid)
    if row is None:
        raise HTTPException(404, f"Unknown container_id: {cid}")
    col = row["name"]
    if not container.store.list_container_items(cid):
        await svc.sync_container_items(cid, bind_ip_first=True)
    if container.store.count_templates_for_collection(col) < 8:
        await svc.sync_container(cid, platform=platform, detail_limit=80, bind_ip_first=True, collection_name=col)
    else:
        goods = container.store.list_market_goods_by_collection(col, limit=500)
        names = [g["market_hash_name"] for g in goods if g.get("market_hash_name")]
        if names:
            await svc.refresh_prices(names, platform=platform, bind_ip_first=True)
    container.reload_market_data()
    return col


def _collection_priority(collection: str) -> tuple[int, str]:
    try:
        from app.data.cs2_series_registry import ALL_SERIES
        norm = _norm_text(collection)
        for item in ALL_SERIES:
            names = [item.chinese_name, item.english_name, *item.aliases]
            if any(_norm_text(name) == norm for name in names):
                return (item.priority_tier, item.release_group)
    except Exception:
        pass
    return (9, "")


def _candidate_collections_for_reco(req: RecommendationRequest, selected: str | None) -> list[str]:
    input_rarity = previous_rarity(req.target_rarity)
    if input_rarity is None:
        return []
    kind = ContractKind.SPECIAL_COVERT if req.target_rarity == Rarity.EXTRAORDINARY else ContractKind.REGULAR
    collections = [selected] if selected else container.catalog.collections()
    ranked: list[tuple[int, int, str, str]] = []
    for collection in collections:
        if not collection:
            continue
        inputs = container.catalog.input_candidates(collection, input_rarity)
        outputs = container.catalog.output_candidates(collection, input_rarity, kind, req.stattrak)
        if not inputs or not outputs:
            continue
        quote_hits = sum(
            1 for quote_hash in container.quotes
            if any(skin.market_hash_base in quote_hash for skin in inputs[:20])
        )
        priority, release = _collection_priority(collection)
        ranked.append((priority, -quote_hits, release, collection))
    ranked.sort(key=lambda row: (row[0], row[1], row[2], row[3]))
    return [row[3] for row in ranked[:8]]


async def _refresh_recommendation_quotes(req: RecommendationRequest, selected: str | None) -> None:
    if not container.settings.csqaq_api_token:
        return
    input_rarity = previous_rarity(req.target_rarity)
    if input_rarity is None:
        return
    contract_size = 5 if req.target_rarity == Rarity.EXTRAORDINARY else 10
    names: list[str] = []
    seen: set[str] = set()
    for collection in _candidate_collections_for_reco(req, selected):
        inputs = container.catalog.input_candidates(collection, input_rarity)
        for skin in inputs[:10]:
            float_value = skin.min_float + (skin.max_float - skin.min_float) * (
                0.04 if req.enable_float_targeting else 0.35
            )
            try:
                wear = wear_from_float(float_value)
                input_name = skin.market_hash_name(wear, req.stattrak)
                if input_name not in seen:
                    seen.add(input_name)
                    names.append(input_name)
                dummy = Material(
                    skin=skin,
                    float_value=float_value,
                    buy_price=1.0,
                    platform=req.platform,
                    stattrak=req.stattrak,
                    liquidity=0,
                )
                for outcome in container.rules.calculate_outcomes([dummy] * contract_size)[1]:
                    if outcome.market_hash_name not in seen:
                        seen.add(outcome.market_hash_name)
                        names.append(outcome.market_hash_name)
            except ValueError:
                continue
            if len(names) >= 450:
                break
        if len(names) >= 450:
            break

    missing = [name for name in names if name not in container.quotes]
    if not missing:
        return
    for start in range(0, len(missing), 50):
        batch = missing[start:start + 50]
        try:
            data = await _client().get_prices_by_market_hash_name(batch)
            new_quotes = quotes_from_csqaq_price_response(data, platform=req.platform)
        except (CSQAQClientError, ValueError):
            continue
        if new_quotes:
            container.store.save_quotes(list(new_quotes.values()))
            container.quotes.update(new_quotes)


def _wears_for_skin(skin) -> list[Wear]:
    wears: list[Wear] = []
    for wear, lower, upper in WEAR_THRESHOLDS:
        if min(skin.max_float, upper) > max(skin.min_float, lower):
            wears.append(wear)
    return wears or [wear_from_float(min(max(skin.min_float, 0.15), skin.max_float))]


def _container_price_map(collections: set[str]) -> dict[tuple[str, str], float]:
    if not collections:
        return {}
    with container.store.connect() as conn:
        rows = conn.execute(
            """
            SELECT c.name AS collection, ci.localized_name, MIN(ci.price) AS price
            FROM container_items ci
            JOIN containers c ON c.container_id = ci.container_id
            WHERE ci.price IS NOT NULL AND ci.price > 0
            GROUP BY c.name, ci.localized_name
            """
        ).fetchall()
    return {
        (row["collection"], _norm_text(row["localized_name"])): float(row["price"])
        for row in rows
        if row["collection"] in collections and row["localized_name"]
    }


def _add_container_price_fallbacks(
    quotes: dict[str, MarketQuote],
    collections: set[str],
    platform: str,
) -> dict[str, MarketQuote]:
    price_by_key = _container_price_map(collections)
    if not price_by_key:
        return quotes
    for skin in container.catalog.skins:
        if skin.collection not in collections:
            continue
        price = price_by_key.get((skin.collection, _norm_text(skin.localized_name)))
        if price is None:
            price = price_by_key.get((skin.collection, _norm_text(skin.market_hash_base)))
        if price is None:
            continue
        for wear in _wears_for_skin(skin):
            name = skin.market_hash_name(wear)
            quotes.setdefault(
                name,
                MarketQuote(
                    market_hash_name=name,
                    platform=platform,
                    sell_price=price,
                    sell_num=3,
                    turnover_7d=0,
                ),
            )
    return quotes


def _exact_market_hash_rows(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    if not isinstance(data, dict):
        return []
    if all(isinstance(value, dict) for value in data.values()):
        return [row for row in data.values() if isinstance(row, dict)]
    nested = data.get("data")
    if isinstance(nested, dict):
        return _exact_market_hash_rows(nested)
    return []


_WEAR_VALUE_TO_CN = {
    "Factory New": "崭新出厂",
    "Minimal Wear": "略有磨损",
    "Field-Tested": "久经沙场",
    "Well-Worn": "破损不堪",
    "Battle-Scarred": "战痕累累",
}


def _requested_wear_value(name: str) -> str | None:
    match = re.search(
        r"\((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)$",
        name,
    )
    return match.group(1) if match else None


def _requested_contract_variant(name: str) -> str:
    lowered = (name or "").strip().lower()
    if lowered.startswith("stattrak"):
        return "stattrak"
    if lowered.startswith("souvenir "):
        return "souvenir"
    return "standard"


def _quote_matches_price_request(name: str, quote: MarketQuote | None) -> bool:
    if quote is None:
        return False
    requested_wear = _requested_wear_value(name)
    returned_wear = _requested_wear_value(quote.market_hash_name)
    if requested_wear and requested_wear != returned_wear:
        return False
    if _requested_contract_variant(name) != _requested_contract_variant(quote.market_hash_name):
        return False
    return _norm_text(name) == _norm_text(quote.market_hash_name)


def _base_from_requested_market_hash(name: str) -> str:
    return re.sub(
        r"\s+\((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)$",
        "",
        name,
    )


def _catalog_source_good_id_for_name(name: str) -> int | None:
    base = _base_from_requested_market_hash(name)
    norm_base = _norm_text(base)
    if not norm_base:
        return None
    for skin in container.catalog.skins:
        if not skin.source_good_id:
            continue
        keys = {
            _norm_text(skin.market_hash_base),
            _norm_text(skin.localized_name),
            _norm_text(skin.market_hash_name()),
        }
        if norm_base in keys:
            return skin.source_good_id
    for skin in container.catalog.skins:
        if not skin.source_good_id:
            continue
        combined = _norm_text(f"{skin.market_hash_base}{skin.localized_name or ''}{skin.collection}")
        if norm_base and norm_base in combined:
            return skin.source_good_id
    return None


def _goods_info_from_detail(detail: Any) -> dict[str, Any] | None:
    if not isinstance(detail, dict):
        return None
    goods_info = detail.get("goods_info")
    if isinstance(goods_info, dict):
        return goods_info
    nested = detail.get("data")
    if isinstance(nested, dict) and isinstance(nested.get("goods_info"), dict):
        return nested["goods_info"]
    return None


def _button_good_id_for_wear(detail: Any, wear_value: str | None) -> int | None:
    if not wear_value or not isinstance(detail, dict):
        return None
    expected = _WEAR_VALUE_TO_CN.get(wear_value)
    buttons = detail.get("button_list") or detail.get("buttons") or []
    if isinstance(detail.get("data"), dict):
        buttons = buttons or detail["data"].get("button_list") or []
    for button in buttons:
        if not isinstance(button, dict):
            continue
        label = str(button.get("name") or button.get("label") or "")
        if label == expected or wear_value in label:
            try:
                return int(button.get("id") or button.get("good_id") or button.get("goodId"))
            except (TypeError, ValueError):
                return None
    return None


async def _fetch_exact_detail_quote(name: str, platform: str) -> MarketQuote | None:
    good_id = container.store.get_market_good_id(name)
    if good_id is None:
        good_id = _catalog_source_good_id_for_name(name)
    detail: Any | None = None
    if good_id is not None:
        detail = await _client().get_good_detail(good_id)
        wear_good_id = _button_good_id_for_wear(detail, _requested_wear_value(name))
        if wear_good_id is not None and wear_good_id != good_id:
            detail = await _client().get_good_detail(wear_good_id)
    if detail is None:
        found = await _client().get_good_id(name, page_index=1, page_size=20)
        rows = _exact_market_hash_rows(found)
        exact = next(
            (
                row
                for row in rows
                if _norm_text(row.get("market_hash_name") or row.get("marketHashName")) == _norm_text(name)
            ),
            None,
        )
        if not exact:
            return None
        good_id = exact.get("id") or exact.get("good_id") or exact.get("goodId")
        if good_id is None:
            return None
        detail = await _client().get_good_detail(good_id)
    goods_info = _goods_info_from_detail(detail)
    if not isinstance(goods_info, dict):
        return None
    goods_info = dict(goods_info)
    goods_info.setdefault("market_hash_name", name)
    quotes = quotes_from_good_infos([goods_info], platform=platform)
    quote = quotes.get(goods_info.get("market_hash_name")) or next(iter(quotes.values()), None)
    if quote and quote.market_hash_name != name:
        quote = MarketQuote(
            market_hash_name=name,
            platform=quote.platform,
            sell_price=quote.sell_price,
            sell_num=quote.sell_num,
            buy_price=quote.buy_price,
            buy_num=quote.buy_num,
            turnover_7d=quote.turnover_7d,
            updated_at=quote.updated_at,
        )
    return quote


def _quote_payload(q: MarketQuote, source: str) -> dict[str, Any]:
    return {
        "market_hash_name": q.market_hash_name,
        "sell_price": q.sell_price,
        "sell_num": q.sell_num,
        "buy_price": q.buy_price,
        "buy_num": q.buy_num,
        "turnover_7d": q.turnover_7d,
        "platform": q.platform,
        "observed_at": q.updated_at.isoformat() if q.updated_at else None,
        "source": source,
    }


def _quote_book_for_materials(materials: list[Material], platform: str) -> dict[str, MarketQuote]:
    collections = {m.skin.collection for m in materials if m.skin.collection}
    return _add_container_price_fallbacks(dict(container.quotes), collections, platform)


def _fallback_quote_for_market_hash(name: str, platform: str) -> MarketQuote | None:
    base = re.sub(r"\s+\((Factory New|Minimal Wear|Field-Tested|Well-Worn|Battle-Scarred)\)$", "", name)
    matches = [
        skin for skin in container.catalog.skins
        if _norm_text(skin.market_hash_base) == _norm_text(base)
        or _norm_text(skin.localized_name) == _norm_text(base)
        or any(skin.market_hash_name(wear) == name for wear in _wears_for_skin(skin))
    ]
    collections = {skin.collection for skin in matches if skin.collection}
    book = _add_container_price_fallbacks({}, collections, platform)
    return book.get(name)


def _recommendation_quote_book(req: RecommendationRequest, selected: str | None) -> dict[str, MarketQuote]:
    quotes = dict(container.quotes)
    collections = set(_candidate_collections_for_reco(req, selected))
    if not collections:
        return quotes
    return _add_container_price_fallbacks(quotes, collections, req.platform)


def _quote_depth(q: MarketQuote | None) -> int:
    if q is None:
        return 0
    return max(q.sell_num, 0) + max(q.buy_num, 0) + max(q.turnover_7d, 0)


def _float_for_requested_wear(skin, wear: Wear) -> float | None:
    for enum_wear, lower, upper in WEAR_THRESHOLDS:
        if enum_wear != wear:
            continue
        lo = max(float(skin.min_float), lower)
        hi = min(float(skin.max_float), upper)
        if hi <= lo:
            return None
        return lo + (hi - lo) * 0.35
    return None


async def _live_quote_or_cache(name: str, platform: str) -> MarketQuote | None:
    local = _load_latest_quotes_for_price_request(platform)
    q = local.get(name)
    if q and q.sell_price > 0 and _quote_matches_price_request(name, q):
        return q
    if container.settings.csqaq_api_token:
        try:
            q = await _fetch_exact_detail_quote(name, platform)
            if q and q.sell_price > 0:
                container.store.save_quotes([q])
                container.quotes[q.market_hash_name] = q
                return q
        except (CSQAQClientError, ValueError):
            pass
    q = local.get(name)
    if q and q.sell_price > 0 and _quote_matches_price_request(name, q):
        return q
    return _fallback_quote_for_market_hash(name, platform)


def _scan_quote_or_fallback(
    name: str,
    platform: str,
    local: dict[str, MarketQuote] | None = None,
) -> MarketQuote | None:
    local = local if local is not None else _load_latest_quotes_for_price_request(platform)
    q = local.get(name)
    if q and q.sell_price > 0 and _quote_matches_price_request(name, q):
        return q
    return _fallback_quote_for_market_hash(name, platform)


async def _quote_book_for_opportunity_outcomes(
    outcome_names: list[str],
    platform: str,
    max_detail_fallbacks: int = 10,
) -> dict[str, MarketQuote]:
    quote_book = dict(container.quotes)
    missing = [name for name in outcome_names if name not in quote_book]
    if missing and container.settings.csqaq_api_token:
        try:
            data = await _client().get_prices_by_market_hash_name(missing[:50])
            new_quotes = quotes_from_csqaq_price_response(data, platform=platform)
            if new_quotes:
                container.store.save_quotes(list(new_quotes.values()))
                container.quotes.update(new_quotes)
                quote_book.update(new_quotes)
        except (CSQAQClientError, ValueError):
            pass

    still_missing = [name for name in outcome_names if name not in quote_book]
    for name in still_missing[:max_detail_fallbacks]:
        q = await _live_quote_or_cache(name, platform)
        if q:
            quote_book[name] = q
    return quote_book


def _scan_quote_book_for_outcomes(
    outcome_names: list[str],
    platform: str,
    local: dict[str, MarketQuote] | None = None,
) -> dict[str, MarketQuote]:
    quote_book = dict(local or container.quotes)
    for name in outcome_names:
        if name in quote_book:
            continue
        q = _fallback_quote_for_market_hash(name, platform)
        if q:
            quote_book[name] = q
    return quote_book


def _opportunity_collections(req: MarketOpportunityRequest, input_rarity: Rarity, kind: ContractKind) -> list[str]:
    collections = [req.collection] if req.collection else container.catalog.collections()
    ranked: list[tuple[int, int, str, str]] = []
    for collection in collections:
        if not collection:
            continue
        inputs = container.catalog.input_candidates(collection, input_rarity)
        outputs = container.catalog.output_candidates(collection, input_rarity, kind, req.stattrak)
        if not inputs or not outputs:
            continue
        quote_hits = sum(
            1 for quote_hash in container.quotes
            if any(skin.market_hash_base in quote_hash for skin in inputs[:12])
        )
        priority, release = _collection_priority(collection)
        ranked.append((priority, -quote_hits, release, collection))
    ranked.sort(key=lambda row: (row[0], row[1], row[2], row[3]))
    return [row[3] for row in ranked]


@app.post("/api/live/opportunities")
async def live_market_opportunities(req: MarketOpportunityRequest):
    """按当前市场价与用户约束扫描候选正期望合成组合。"""
    input_rarity = previous_rarity(req.target_rarity)
    if input_rarity is None:
        return {"count": 0, "items": [], "reason": "目标稀有度没有可用输入层级。"}
    kind = ContractKind.SPECIAL_COVERT if req.target_rarity == Rarity.EXTRAORDINARY else ContractKind.REGULAR
    contract_size = 5 if kind == ContractKind.SPECIAL_COVERT else 10
    try:
        requested_wear = Wear(req.wear)
    except ValueError:
        raise HTTPException(400, f"Unknown wear: {req.wear}")

    platform = _price_platform_key(req.platform)
    items: list[dict[str, Any]] = []
    tried = 0
    scan_quotes = _load_latest_quotes_for_price_request(platform)
    scanned_collections = _opportunity_collections(req, input_rarity, kind)
    for collection in scanned_collections:
        inputs = container.catalog.input_candidates(collection, input_rarity)
        inputs = sorted(inputs, key=lambda skin: (skin.market_hash_base, skin.source_good_id or 0))
        for skin in inputs:
            if tried >= req.candidate_limit:
                break
            if req.stattrak and (skin.is_souvenir or not skin.stattrak_eligible):
                continue
            float_value = _float_for_requested_wear(skin, requested_wear)
            if float_value is None:
                continue
            material_name = skin.market_hash_name(requested_wear, req.stattrak)
            tried += 1
            quote = _scan_quote_or_fallback(material_name, platform, scan_quotes)
            if quote is None or quote.sell_price <= 0 or _quote_depth(quote) < req.min_liquidity:
                continue
            buffered_price = quote.sell_price * (1 + req.cost_buffer_pct)
            total_cost = buffered_price * contract_size
            if total_cost > req.budget:
                continue
            material = Material(
                skin=skin,
                float_value=float_value,
                buy_price=buffered_price,
                platform=platform,
                stattrak=req.stattrak,
                liquidity=_quote_depth(quote),
            )
            materials = [material] * contract_size
            try:
                outcomes = container.rules.calculate_outcomes(materials)[1]
            except ValueError:
                continue
            outcome_names = list({outcome.market_hash_name for outcome in outcomes})
            quote_book = _scan_quote_book_for_outcomes(outcome_names, platform, scan_quotes)
            quote_book[material_name] = MarketQuote(
                market_hash_name=material_name,
                platform=quote.platform,
                sell_price=buffered_price,
                sell_num=quote.sell_num,
                buy_price=quote.buy_price,
                buy_num=quote.buy_num,
                turnover_7d=quote.turnover_7d,
                updated_at=quote.updated_at,
            )
            try:
                evaluation = container.evaluator.evaluate(
                    f"live_scan:{collection}:{skin.id}:{requested_wear.value}:{req.stattrak}",
                    materials,
                    quote_book,
                    risk_level=req.risk_level,
                )
            except ValueError:
                continue
            data = evaluation_to_dict(evaluation)
            tm = data.get("trading_metrics", {})
            if data["t7_roi"] < req.min_roi:
                continue
            if tm.get("loss_probability", 1.0) > req.max_loss_probability:
                continue
            data["scan"] = {
                "collection": collection,
                "material_market_hash_name": material_name,
                "material_price": quote.sell_price,
                "buffered_material_price": buffered_price,
                "cost_buffer_pct": req.cost_buffer_pct,
                "contract_size": contract_size,
                "wear": requested_wear.value,
                "stattrak": req.stattrak,
                "material_platform": quote.platform,
                "material_liquidity": _quote_depth(quote),
                "quoted_outputs": sum(1 for name in outcome_names if name in quote_book),
                "output_count": len(outcome_names),
            }
            data["plain_summary"] = {
                "predicted_success_rate": tm.get("profit_probability", tm.get("win_probability", 0.0)),
                "loss_probability": tm.get("loss_probability", 0.0),
                "model_confidence": tm.get("model_confidence", 0.0),
                "expected_profit": data["t7_profit"],
                "expected_roi": data["t7_roi"],
                "static_roi": data["static_roi"],
            }
            items.append(data)
            if len(items) >= max(req.limit * 3, req.limit):
                break
        if tried >= req.candidate_limit or len(items) >= max(req.limit * 3, req.limit):
            break

    items.sort(
        key=lambda item: (
            item.get("score", 0.0),
            item.get("t7_roi", 0.0),
            item.get("trading_metrics", {}).get("profit_probability", 0.0),
        ),
        reverse=True,
    )
    return {
        "count": min(len(items), req.limit),
        "items": items[:req.limit],
        "scanned_candidates": tried,
        "scanned_collections": scanned_collections[:12],
        "filters": req.model_dump(),
    }


# ── 核心：炉子评估（单一入口）────────────────────────────────

@app.post("/api/recipes/evaluate")
def evaluate_recipe(req: EvaluationRequest):
    """评估用户给出的炼金配方。

    返回完整的量化交易分析：产出、T+7期望、夏普比率、VaR/CVaR、
    因子分解、胜率、流动性评分。
    """
    skins = {s.id: s for s in container.catalog.skins}
    materials: list[Material] = []
    for item in req.materials:
        skin = skins.get(item.skin_id)
        if skin is None:
            raise HTTPException(404, f"Unknown skin_id: {item.skin_id}")
        materials.append(Material(
            skin=skin, float_value=item.float_value, buy_price=item.buy_price,
            platform=item.platform, stattrak=item.stattrak, liquidity=item.liquidity,
        ))
    platform = materials[0].platform if materials else container.settings.default_platform
    quote_book = _quote_book_for_materials(materials, platform)
    try:
        evaluation = container.evaluator.evaluate(
            req.recipe_id, materials, quote_book, risk_level=req.risk_level)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return evaluation_to_dict(evaluation)


# ── 前端实时评估 API ─────────────────────────────────────────

@app.post("/api/search/skins")
async def search_skins(req: SkinSearchRequest):
    """模糊搜索饰品 - 本地库 + CSQAQ 联想"""
    query = req.query.strip()
    if not query:
        return {"items": []}

    # 1) 本地库搜索
    local_results = []
    for s in container.catalog.skins:
        if query.lower() in (s.localized_name or "").lower() or \
           query.lower() in (s.market_hash_base or "").lower():
            local_results.append({
                "id": s.id,
                "market_hash_base": s.market_hash_base,
                "localized_name": s.localized_name,
                "image_url": s.image_url,
                "collection": s.collection,
                "rarity": s.rarity.value,
                "min_float": s.min_float,
                "max_float": s.max_float,
                "special_kind": s.special_kind.value,
                "source": "local",
            })

    # 2) CSQAQ 联想
    csqaq_results = []
    if container.settings.csqaq_api_token:
        try:
            suggest = await _client().search_suggest(query)
            if isinstance(suggest, list):
                for item in suggest[:30]:
                    if isinstance(item, dict):
                        csqaq_results.append({
                            "id": f"csqaq_{item.get('good_id', '')}",
                            "market_hash_base": item.get("market_hash_name", ""),
                            "localized_name": item.get("localized_name"),
                            "image_url": item.get("image_url"),
                            "collection": item.get("collection_name", ""),
                            "rarity": "unknown",
                            "source": "csqaq",
                        })
        except CSQAQClientError:
            pass

    # 合并去重
    seen = set()
    merged = []
    for item in local_results + csqaq_results:
        key = item.get("market_hash_base") or item.get("localized_name") or item.get("id")
        if key and key not in seen:
            seen.add(key)
            merged.append(item)
            if len(merged) >= req.limit:
                break

    # 补充库存标记：是否有历史数据
    with container.store.connect() as conn:
        has_history = {
            row[0] for row in conn.execute(
                "SELECT DISTINCT market_hash_name FROM price_history_daily WHERE platform=?",
                (container.settings.default_platform,),
            ).fetchall()
        }
    for item in merged:
        base = item.get("market_hash_base", "")
        item["has_history"] = any(base in h for h in has_history)

    return {"items": merged, "total": len(merged)}


@app.post("/api/live/prices")
async def live_prices(req: PriceFetchRequest):
    """实时拉取饰品当前报价"""
    names = req.market_hash_names[:50]
    if not names:
        return {"items": {}}

    platform = _price_platform_key(req.platform)
    local = _load_latest_quotes_for_price_request(platform)
    result: dict[str, Any] = {}
    source_by_name: dict[str, str] = {}
    exact_by_name: dict[str, bool] = {}
    error_message: str | None = None
    requested_by_norm: dict[str, list[str]] = {}
    for name in names:
        requested_by_norm.setdefault(_norm_text(name), []).append(name)

    fetch_names = names if req.force_refresh else [n for n in names if n not in local]
    if fetch_names and container.settings.csqaq_api_token:
        try:
            data = await _client().get_prices_by_market_hash_name(fetch_names)
            quotes = quotes_from_csqaq_price_response(data, platform=platform)
            for q in quotes.values():
                container.store.save_quotes([q])
                local[q.market_hash_name] = q
                container.quotes[q.market_hash_name] = q
                source_by_name[q.market_hash_name] = "csqaq_live"
                for requested_name in requested_by_norm.get(_norm_text(q.market_hash_name), []):
                    if not _quote_matches_price_request(requested_name, q):
                        continue
                    local[requested_name] = q
                    source_by_name[requested_name] = "csqaq_live" if requested_name == q.market_hash_name else "csqaq_live_exact_alias"
                    exact_by_name[requested_name] = True
        except (CSQAQClientError, ValueError) as exc:
            error_message = str(getattr(exc, "message", exc))

    if req.allow_fallback and container.settings.csqaq_api_token:
        for name in names:
            cached_quote = local.get(name)
            cached_exact = _quote_matches_price_request(name, cached_quote)
            if cached_quote and cached_exact and (not req.force_refresh or exact_by_name.get(name) or source_by_name.get(name) == "csqaq_detail"):
                continue
            try:
                q = await _fetch_exact_detail_quote(name, platform)
            except (CSQAQClientError, ValueError) as exc:
                error_message = str(getattr(exc, "message", exc))
                continue
            if q:
                container.store.save_quotes([q])
                local[name] = q
                container.quotes[name] = q
                source_by_name[name] = "csqaq_detail"
                exact_by_name[name] = _quote_matches_price_request(name, q)

    for n in names:
        q = local.get(n)
        source = source_by_name.get(n, "quote_cache")
        if q:
            result[n] = _quote_payload(q, source)
    payload = {"items": result, "missing": [name for name in names if name not in result]}
    payload["diagnostics"] = {
        "requested_platform": req.platform,
        "resolved_platform": platform,
        "best_platform_mode": _is_best_price_platform(platform),
        "token_configured": bool(container.settings.csqaq_api_token),
        "force_refresh": req.force_refresh,
        "allow_fallback": req.allow_fallback,
        "items": {
            name: {
                "requested_market_hash_name": name,
                "returned_market_hash_name": result.get(name, {}).get("market_hash_name"),
                "platform": result.get(name, {}).get("platform"),
                "source": result.get(name, {}).get("source"),
                "exact_match": _quote_matches_price_request(name, local.get(name)),
                "requested_wear": _requested_wear_value(name),
                "returned_wear": _requested_wear_value(result.get(name, {}).get("market_hash_name") or ""),
                "requested_variant": _requested_contract_variant(name),
                "returned_variant": _requested_contract_variant(result.get(name, {}).get("market_hash_name") or ""),
                "cache_hit": name in local and name not in source_by_name,
                "missing": name not in result,
            }
            for name in names
        },
    }
    if error_message:
        payload["error"] = error_message
        payload["diagnostics"]["error"] = error_message
    elif fetch_names and not container.settings.csqaq_api_token:
        payload["error"] = "CSQAQ_API_TOKEN 未配置，无法实时拉取市场价。"
        payload["diagnostics"]["error"] = payload["error"]
    return payload


@app.get("/api/live/history/{good_id}")
async def live_history(good_id: int, platform: str = "buff", period: str = "180"):
    """实时拉取饰品半年历史价格"""
    if not container.settings.csqaq_api_token:
        return {"timestamps": [], "prices": [], "source": "no_token"}

    history_platform = _history_platform_for_quote(f"live_{good_id}", platform)
    try:
        chart = await _client().get_chart(
            good_id=good_id, key="sell_price",
            platform=_csqaq_platform_code(history_platform),
            period=period,
        )
        if isinstance(chart, dict):
            ts = chart.get("timestamp", [])
            vals = chart.get("main_data", [])
            # 入库
            name = f"live_{good_id}"
            ph = PriceHistory(market_hash_name=name, timestamps=ts, prices=vals, volumes=[0]*len(ts))
            container.store.save_history(ph, history_platform)
            return {"timestamps": ts[-180:], "prices": vals[-180:], "source": "csqaq", "good_id": good_id, "platform": history_platform}
        return {"timestamps": [], "prices": [], "source": "empty"}
    except CSQAQClientError as e:
        return {"error": e.message, "timestamps": [], "prices": []}


@app.post("/api/live/evaluate")
async def live_evaluate(req: EvaluateWithFetchRequest):
    """前端完整评估：输入材料配方，自动拉产物数据和T+7预测"""
    skins = {s.id: s for s in container.catalog.skins}

    materials: list[Material] = []
    for item in req.input_items:
        skin = skins.get(item.skin_id)
        if skin is None:
            raise HTTPException(404, f"Unknown skin_id: {item.skin_id}")
        materials.append(Material(
            skin=skin, float_value=item.float_value,
            buy_price=item.buy_price, platform=item.platform,
            stattrak=item.stattrak, liquidity=item.liquidity,
        ))

    if not materials:
        raise HTTPException(400, "至少需要一件材料")
    platform = materials[0].platform or container.settings.default_platform

    # 自动同步产物报价和半年历史
    if req.auto_fetch and container.settings.csqaq_api_token:
        try:
            # calculate_outcomes to find output items
            outcomes = container.rules.calculate_outcomes(materials)[1]
        except ValueError:
            outcomes = []
        if outcomes:
            # 收集产物 market_hash_name
            output_names = list(set(o.market_hash_name for o in outcomes))[:50]
            # 拉报价
            try:
                data = await _client().get_prices_by_market_hash_name(output_names)
                new_quotes = quotes_from_csqaq_price_response(data, platform=platform)
                for q in new_quotes.values():
                    container.store.save_quotes([q])
                    container.quotes[q.market_hash_name] = q
            except (CSQAQClientError, ValueError):
                pass
            missing_output_names = [name for name in output_names if name not in container.quotes]
            for name in missing_output_names[:20]:
                try:
                    q = await _fetch_exact_detail_quote(name, platform)
                except (CSQAQClientError, ValueError):
                    continue
                if q:
                    container.store.save_quotes([q])
                    container.quotes[q.market_hash_name] = q
            # 拉历史
            for o in outcomes[:16]:
                sid = o.skin.source_good_id
                if sid:
                    history_platform = _history_platform_for_quote(o.market_hash_name, platform)
                    try:
                        chart = await _client().get_chart(
                            good_id=sid, key="sell_price",
                            platform=_csqaq_platform_code(history_platform),
                            period="180",
                        )
                        if isinstance(chart, dict):
                            ph = PriceHistory(
                                market_hash_name=o.market_hash_name,
                                timestamps=chart.get("timestamp", []),
                                prices=chart.get("main_data", []),
                                volumes=[0]*len(chart.get("main_data", [])),
                            )
                            container.store.save_history(ph, history_platform)
                    except CSQAQClientError:
                        pass
                    await asyncio.sleep(0.3)

    quote_book = _quote_book_for_materials(materials, platform)
    try:
        evaluation = container.evaluator.evaluate(
            req.recipe_id, materials, quote_book, risk_level=req.risk_level,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))

    result = evaluation_to_dict(evaluation)
    avg_input_float = sum(m.float_value for m in materials) / len(materials)
    avg_normalized_float = sum(m.normalized_float for m in materials) / len(materials)
    result["float_diagnostics"] = {
        "avg_input_float": avg_input_float,
        "avg_normalized_float": avg_normalized_float,
        "formula": "output_float = output_min + mean((input_float-input_min)/(input_max-input_min)) * (output_max-output_min)",
        "wear_mix": {
            wear.value: sum(1 for m in materials if m.wear == wear)
            for wear in Wear
            if any(m.wear == wear for m in materials)
        },
    }

    # 补充材料品的实时报价
    material_quotes = {}
    for m in materials:
        for wear_tag in Wear:
            mhn = m.skin.market_hash_name(wear_tag, m.stattrak)
            q = quote_book.get(mhn)
            if q:
                material_quotes[mhn] = _quote_payload(q, "quote_or_container")
    result["material_quotes"] = material_quotes

    return result


_FLOW_SMOKE_CASES = [
    {"case_id": "gamma_milspec", "name": "伽玛武器箱 军规合成受限", "collection": "伽玛武器箱", "rarity": Rarity.MIL_SPEC},
    {"case_id": "dreams_milspec", "name": "梦魇武器箱 军规合成受限", "collection": "梦魇武器箱", "rarity": Rarity.MIL_SPEC},
    {"case_id": "recoil_milspec", "name": "反冲武器箱 军规合成受限", "collection": "反冲武器箱", "rarity": Rarity.MIL_SPEC},
]


def _smoke_skin_for_case(collection: str, rarity: Rarity):
    candidates = [
        skin for skin in container.catalog.skins
        if skin.collection == collection
        and skin.rarity == rarity
        and not skin.is_contraband
        and skin.special_kind.value == "none"
    ]
    candidates.sort(key=lambda skin: (skin.market_hash_base, skin.source_good_id or 0))
    return candidates[0] if candidates else None


def _smoke_float_for_skin(skin) -> tuple[Wear, float]:
    wears = _wears_for_skin(skin)
    wear = wears[0]
    for candidate in wears:
        if candidate == Wear.FACTORY_NEW:
            wear = candidate
            break
    for enum_wear, lower, upper in WEAR_THRESHOLDS:
        if enum_wear == wear:
            lo = max(skin.min_float, lower)
            hi = min(skin.max_float, upper)
            return wear, lo + (hi - lo) * 0.35
    return wear, min(max(skin.min_float, 0.15), skin.max_float)


@app.post("/api/live/smoke-test")
async def live_flow_smoke_test(max_cases: int = 2, max_outputs: int = 6):
    """Run a few end-to-end front-end workflow recipes without exposing them as recommendations."""
    cases: list[dict[str, Any]] = []
    max_cases = min(max(max_cases, 1), len(_FLOW_SMOKE_CASES))
    max_outputs = min(max(max_outputs, 0), 12)
    for spec in _FLOW_SMOKE_CASES[:max_cases]:
        skin = _smoke_skin_for_case(spec["collection"], spec["rarity"])
        if skin is None:
            cases.append({**spec, "ok": False, "error": "本地目录缺少该收藏品/稀有度材料。"})
            continue
        wear, float_value = _smoke_float_for_skin(skin)
        material_name = skin.market_hash_name(wear)
        try:
            quote = await _fetch_exact_detail_quote(material_name, "best")
        except (CSQAQClientError, ValueError) as exc:
            cases.append({**spec, "ok": False, "material": material_name, "error": str(getattr(exc, "message", exc))})
            continue
        if quote is None:
            cases.append({**spec, "ok": False, "material": material_name, "error": "材料市场价未返回。"})
            continue
        container.store.save_quotes([quote])
        container.quotes[quote.market_hash_name] = quote
        materials = [
            Material(
                skin=skin,
                float_value=float_value,
                buy_price=quote.sell_price,
                platform="best",
                stattrak=False,
                liquidity=quote.sell_num + quote.buy_num + quote.turnover_7d,
            )
            for _ in range(10)
        ]
        try:
            outcomes = container.rules.calculate_outcomes(materials)[1]
        except ValueError as exc:
            cases.append({**spec, "ok": False, "material": material_name, "error": str(exc)})
            continue
        fetched_outputs = 0
        for outcome in outcomes[:max_outputs]:
            try:
                output_quote = await _fetch_exact_detail_quote(outcome.market_hash_name, "best")
            except (CSQAQClientError, ValueError):
                output_quote = None
            if output_quote:
                fetched_outputs += 1
                container.store.save_quotes([output_quote])
                container.quotes[output_quote.market_hash_name] = output_quote
        quote_book = _quote_book_for_materials(materials, "best")
        try:
            evaluation = container.evaluator.evaluate("flow_smoke", materials, quote_book, risk_level=RiskLevel.BALANCED)
        except ValueError as exc:
            cases.append({**spec, "ok": False, "material": material_name, "error": str(exc)})
            continue
        result = evaluation_to_dict(evaluation)
        cases.append({
            **spec,
            "ok": True,
            "material": material_name,
            "material_price": quote.sell_price,
            "material_platform": quote.platform,
            "output_count": len(outcomes),
            "fetched_output_quotes": fetched_outputs,
            "total_cost": result["total_cost"],
            "static_ev": result["static_ev"],
            "t7_ev": result["t7_ev"],
            "t7_roi": result["t7_roi"],
            "loss_probability": result["trading_metrics"].get("loss_probability"),
            "warnings": result.get("warnings", [])[:5],
        })
    return {"ok": any(case.get("ok") for case in cases), "cases": cases}


@app.get("/api/algorithm/recipes")
def list_classic_recipes():
    mgr = ClassicRecipeManager()
    return {
        "count": len(mgr.all_recipes()),
        "series_ids": list(mgr.get_all_series_ids()),
        "items": [{
            "recipe_id": r.recipe_id, "name": r.name,
            "category": r.category, "ratios_label": r.ratios_label,
            "series_mix": [{"series_id": m.series_id, "ratio": m.ratio,
                            "input_rarity": m.input_rarity}
                           for m in r.series_mix],
            "input_rarity": r.input_rarity, "target_rarity": r.target_rarity,
            "stattrak": r.stattrak,
            "target_output_descriptions": r.target_output_descriptions,
            "risk_tags": r.risk_tags, "description": r.description, "tier": r.tier,
        } for r in mgr.all_recipes()],
    }


@app.get("/api/algorithm/metrics")
def get_algorithm_metrics():
    rows = container.store.count_history_rows(container.settings.default_platform)
    loaded = bool(getattr(container.predictor, "bundle", None))
    return {
        "system_status": {
            "history_rows": rows,
            "model_loaded": loaded,
            "model_confidence": getattr(container.predictor, "bundle", {}).get("confidence", 0.0) if loaded else 0.0,
            "catalog_skins": len(container.catalog.skins),
            "quotes_count": len(container.quotes),
        },
        "classic_recipes_count": len(ClassicRecipeManager().all_recipes()),
        "algorithm_capabilities": {
            "t7_prediction": True, "factor_decomposition": True,
            "risk_assessment": True, "sharpe_ratio": True, "var_cvar": True,
        },
    }


# ── CSQAQ 代理端点 ────────────────────────────────────────────

@app.get("/api/csqaq/status")
def csqaq_status():
    return {
        "token_configured": bool(container.settings.csqaq_api_token),
        "base_url": container.settings.csqaq_base_url,
        "last_bind_result": _last_bind_result or _client().last_bind_message,
        "last_bind_error": _last_bind_error or _client().last_bind_error,
        "last_sync_result": _last_sync_result, "last_sync_error": _last_sync_error,
        "last_model_result": _last_model_result, "last_model_error": _last_model_error,
    }

@app.post("/api/csqaq/test")
async def csqaq_test(req: CSQAQConnectionTestRequest):
    try:
        data = await _client().get_prices_by_market_hash_name([req.sample_market_hash_name])
    except CSQAQClientError as e:
        return _csqaq_error(e)
    return {"ok": True, "sample_market_hash_name": req.sample_market_hash_name,
            "data_keys": list(data.keys()) if isinstance(data, dict) else []}

@app.post("/api/csqaq/bind-local-ip")
async def csqaq_bind_ip():
    global _last_bind_error, _last_bind_result
    try:
        data = await _client().ensure_bound(force=True)
    except CSQAQClientError as e:
        _last_bind_error = e.message; raise HTTPException(400, str(e))
    _last_bind_result = str(data); _last_bind_error = None
    return {"ok": True, "data": data}

@app.get("/api/csqaq/good-id")
async def csqaq_good_id(search: str, page_index: int = 1, page_size: int = 20):
    try:
        return {"data": await _client().get_good_id(search, page_index=page_index, page_size=page_size)}
    except CSQAQClientError as e:
        raise HTTPException(400, str(e))

@app.get("/api/csqaq/search-suggest")
async def csqaq_search_suggest(text: str):
    try:
        return {"data": await _client().search_suggest(text)}
    except CSQAQClientError as e:
        raise HTTPException(400, str(e))

@app.get("/api/csqaq/containers")
async def csqaq_containers():
    try:
        return {"data": await _client().get_container_list()}
    except CSQAQClientError as e:
        raise HTTPException(400, str(e))

@app.post("/api/csqaq/prices")
async def csqaq_prices(names: list[str]):
    try:
        return {"data": await _client().get_prices_by_market_hash_name(names)}
    except (CSQAQClientError, ValueError) as e:
        raise HTTPException(400, str(e))

@app.post("/api/csqaq/prices/normalized")
async def csqaq_prices_normalized(names: list[str], platform: str = "buff"):
    try:
        data = await _client().get_prices_by_market_hash_name(names)
    except (CSQAQClientError, ValueError) as e:
        raise HTTPException(400, str(e))
    quotes = quotes_from_csqaq_price_response(data, platform=platform)
    return {"count": len(quotes), "items": [{
        "market_hash_name": q.market_hash_name, "platform": q.platform,
        "sell_price": q.sell_price, "sell_num": q.sell_num,
        "buy_price": q.buy_price, "buy_num": q.buy_num, "turnover_7d": q.turnover_7d,
    } for q in quotes.values()]}

@app.post("/api/csqaq/sync/container")
async def csqaq_sync_container(req: CSQAQSyncContainerRequest):
    try:
        s = await _sync().sync_container(req.container_id, platform=req.platform,
                                          detail_limit=req.detail_limit, bind_ip_first=req.bind_ip_first)
    except CSQAQClientError as e:
        return _csqaq_error(e)
    container.reload_market_data()
    return {"ok": True, "summary": s.__dict__}

@app.post("/api/csqaq/sync/containers")
async def csqaq_sync_containers(req: CSQAQSyncContainersRequest):
    try:
        s = await _sync().sync_containers(platform=req.platform, container_limit=req.container_limit,
                                           detail_limit=req.detail_limit, bind_ip_first=req.bind_ip_first)
    except CSQAQClientError as e:
        return _csqaq_error(e)
    container.reload_market_data()
    return {"ok": True, "summary": s.__dict__}

@app.post("/api/csqaq/sync/templates")
async def csqaq_sync_templates(req: CSQAQSyncTemplatesRequest):
    try:
        s = await _sync().sync_goods_template(page_index=req.page_index, page_size=req.page_size,
                                               platform=req.platform, bind_ip_first=req.bind_ip_first)
    except CSQAQClientError as e:
        return _csqaq_error(e)
    container.reload_market_data()
    return {"ok": True, "summary": s.__dict__}

@app.post("/api/csqaq/sync/prices")
async def csqaq_sync_prices(req: CSQAQSyncPricesRequest):
    try:
        saved = await _sync().refresh_cached_prices(platform=req.platform, limit=req.limit, bind_ip_first=req.bind_ip_first)
    except CSQAQClientError as e:
        return _csqaq_error(e)
    container.reload_market_data()
    return {"ok": True, "quotes": saved}

@app.post("/api/csqaq/sync/histories")
async def csqaq_sync_histories(req: CSQAQSyncHistoriesRequest):
    try:
        saved = await _sync().sync_histories(platform=req.platform, limit=req.limit,
                                              period=req.period, bind_ip_first=req.bind_ip_first)
    except CSQAQClientError as e:
        return _csqaq_error(e)
    return {"ok": True, "history_rows": saved}


# ══════════════════════════════════════════════════════════════════
# 模型报告 API
# ══════════════════════════════════════════════════════════════════

_MODEL_CACHE: dict[str, Any] = {}

def _get_backtest_report(force: bool = False) -> dict:
    if not force and "backtest" in _MODEL_CACHE:
        return _MODEL_CACHE["backtest"]
    out_dir = Path(container.settings.sqlite_db_path).parent
    backtest_path = out_dir / "backtest_report.json"
    model_path = out_dir / "model_report.json"
    if not force and backtest_path.exists():
        backtest_json = json.loads(backtest_path.read_text(encoding="utf-8"))
        model_json = {}
        if model_path.exists():
            model_json = json.loads(model_path.read_text(encoding="utf-8"))
        direction = backtest_json.get("direction", {})
        ic = backtest_json.get("ic", {})
        quantile = backtest_json.get("quantile", {})
        top_k = backtest_json.get("top_k", {})
        strategy = backtest_json.get("strategy", {})
        train = backtest_json.get("train", {})
        test = backtest_json.get("test", {})
        report_data = {
            "status": backtest_json.get("status", "success"),
            "mode": backtest_json.get("mode", "saved_report"),
            "model_available": bool(backtest_json.get("model_available", True)),
            "raw_history": backtest_json.get("raw_history", {}),
            "feature_frame": backtest_json.get("feature_frame", {}),
            "train_rows": train.get("rows", 0),
            "test_rows": test.get("rows", 0),
            "symbols": backtest_json.get("symbols", 0),
            "mae": test.get("mae", model_json.get("metrics", {}).get("mae")),
            "rmse": test.get("rmse", model_json.get("metrics", {}).get("rmse")),
            "direction_accuracy": direction.get(
                "accuracy", model_json.get("metrics", {}).get("direction_accuracy")
            ),
            "alpha_direction": direction.get("alpha_accuracy"),
            "spearman_ic": ic.get("spearman", model_json.get("metrics", {}).get("spearman_ic")),
            "ic_mean": ic.get("mean"),
            "ic_std": ic.get("std"),
            "icir": ic.get("icir", model_json.get("metrics", {}).get("icir")),
            "interval_90_coverage": quantile.get("coverage_90", quantile.get("interval_90")),
            "p05_calibration": quantile.get("p05_calibration", quantile.get("p05_cal")),
            "p95_calibration": quantile.get("p95_calibration", quantile.get("p95_cal")),
            "top10_hit": top_k.get("top10_hit_rate", top_k.get("top10_hit")),
            "top10_avg": top_k.get("top10_avg_return", top_k.get("top10_avg")),
            "top20_hit": top_k.get("top20_hit_rate", top_k.get("top20_hit")),
            "top20_avg": top_k.get("top20_avg_return", top_k.get("top20_avg")),
            "trade_rate": strategy.get("trade_rate"),
            "strategy_sharpe": strategy.get("sharpe"),
            "strategy_sortino": strategy.get("sortino"),
            "strategy_max_dd": strategy.get("max_drawdown"),
            "strategy_calmar": strategy.get("calmar"),
            "long_only_avg": strategy.get("long_only_avg"),
            "long_short_avg": strategy.get("long_short_avg"),
            "groups": backtest_json.get("groups", {}),
            "feature_importance": backtest_json.get(
                "feature_importance", model_json.get("feature_importance", {})
            ),
            "ic_series": backtest_json.get("ic_series", [])[:50],
            "methodology": backtest_json.get("methodology", {}),
            "paper_ready": backtest_json.get("paper_ready", {}),
            "references": backtest_json.get("references", []),
            "limitations": backtest_json.get("limitations", []),
            "report_files": {
                "backtest": str(backtest_path),
                "model": str(model_path),
                "html": str(out_dir / "model_report.html"),
                "paper_results": str(out_dir / "paper_results.md"),
                "charts": str(out_dir / "charts"),
            },
        }
        if not report_data["paper_ready"]:
            report_data["paper_ready"] = _paper_ready_fallback(report_data, backtest_json)
        if not report_data["references"]:
            try:
                from app.domain.backtest_analyzer import ACADEMIC_REFERENCES
                report_data["references"] = ACADEMIC_REFERENCES
            except Exception:
                report_data["references"] = []
        if not report_data["limitations"]:
            report_data["limitations"] = [
                "旧报告未包含完整论文字段；请重新运行回测生成 paper_results.md。",
                "CSQAQ/Buff 报价是市场快照，不等同于真实成交回放。",
            ]
        _MODEL_CACHE["backtest"] = report_data
        return report_data
    from app.domain.backtest_analyzer import BacktestAnalyzer
    ba = BacktestAnalyzer(container.settings.sqlite_db_path)
    r = ba.run_full_backtest(
        platform=container.settings.default_platform,
        prediction_days=7, min_samples=80,
    )
    report_data = {
        "status": r.status, "mode": r.mode, "model_available": r.model_available,
        "raw_history": {"rows": r.raw_history_rows, "symbols": r.raw_history_symbols},
        "feature_frame": {"rows": r.feature_rows, "symbols": r.feature_symbols},
        "train_rows": r.train_rows, "test_rows": r.test_rows, "symbols": r.symbols,
        "mae": r.mae, "rmse": r.rmse,
        "direction_accuracy": r.direction_accuracy, "alpha_direction": r.alpha_direction,
        "spearman_ic": r.spearman_ic, "ic_mean": r.ic_mean, "ic_std": r.ic_std, "icir": r.icir,
        "interval_90_coverage": r.interval_90_coverage,
        "p05_calibration": r.p05_calibration, "p95_calibration": r.p95_calibration,
        "top10_hit": r.top10_hit_rate, "top10_avg": r.top10_avg_return,
        "top20_hit": r.top20_hit_rate, "top20_avg": r.top20_avg_return,
        "trade_rate": r.trade_rate,
        "strategy_sharpe": r.strategy_sharpe, "strategy_sortino": r.strategy_sortino,
        "strategy_max_dd": r.strategy_max_dd, "strategy_calmar": r.strategy_calmar,
        "long_only_avg": r.long_only_avg_return, "long_short_avg": r.long_short_avg_return,
        "groups": {"rarity": r.by_rarity, "collection": r.by_collection,
                   "liquidity_bucket": r.by_liquidity_bucket},
        "feature_importance": r.feature_importance,
        "ic_series": r.ic_series[:50],
        "methodology": r.methodology,
        "paper_ready": r.paper_ready,
        "references": r.references,
        "limitations": r.limitations,
    }
    _MODEL_CACHE["backtest"] = report_data
    return report_data


def _paper_ready_fallback(report: dict[str, Any], raw: dict[str, Any]) -> dict[str, Any]:
    return {
        "sample": {
            "platform": raw.get("platform", container.settings.default_platform),
            "prediction_days": raw.get("prediction_days", 7),
            "raw_history_rows": raw.get("raw_history", {}).get("rows", 0),
            "raw_history_symbols": raw.get("raw_history", {}).get("symbols", 0),
            "feature_rows": raw.get("feature_frame", {}).get("rows", 0),
            "feature_symbols": raw.get("feature_frame", {}).get("symbols", 0),
            "train_rows": report.get("train_rows", 0),
            "test_rows": report.get("test_rows", 0),
            "symbols": report.get("symbols", 0),
            "train_window": [
                raw.get("train", {}).get("start", ""),
                raw.get("train", {}).get("end", ""),
            ],
            "test_window": [
                raw.get("test", {}).get("start", ""),
                raw.get("test", {}).get("end", ""),
            ],
        },
        "prediction": {
            "mae": report.get("mae"),
            "rmse": report.get("rmse"),
            "direction_accuracy": report.get("direction_accuracy"),
            "alpha_direction_accuracy": report.get("alpha_direction"),
            "spearman_ic": report.get("spearman_ic"),
            "ic_mean": report.get("ic_mean"),
            "ic_std": report.get("ic_std"),
            "icir": report.get("icir"),
            "interval_90_coverage": report.get("interval_90_coverage"),
        },
        "ranking_strategy": {
            "top10_hit_rate": report.get("top10_hit"),
            "top10_avg_return": report.get("top10_avg"),
            "top20_hit_rate": report.get("top20_hit"),
            "top20_avg_return": report.get("top20_avg"),
            "trade_rate": report.get("trade_rate"),
            "strategy_sharpe": report.get("strategy_sharpe"),
            "strategy_sortino": report.get("strategy_sortino"),
            "strategy_max_drawdown": report.get("strategy_max_dd"),
            "strategy_calmar": report.get("strategy_calmar"),
        },
        "feature_importance_top10": dict(list((report.get("feature_importance") or {}).items())[:10]),
        "group_tests": report.get("groups", {}),
    }


@app.get("/api/model/report")
def model_report():
    """获取完整模型报告"""
    return _get_backtest_report()


@app.get("/api/model/paper-results")
def model_paper_results():
    """获取课程论文可用结果摘要 Markdown。"""
    out_dir = Path(container.settings.sqlite_db_path).parent
    path = out_dir / "paper_results.md"
    if path.exists():
        report = _get_backtest_report()
        return {
            "exists": True,
            "path": str(path),
            "markdown": path.read_text(encoding="utf-8"),
            "paper_ready": report.get("paper_ready", {}),
            "references": report.get("references", []),
            "limitations": report.get("limitations", []),
        }
    report = _get_backtest_report()
    return {
        "exists": False,
        "path": str(path),
        "message": "paper_results.md will be generated after a successful backtest.",
        "paper_ready": report.get("paper_ready", {}),
        "references": report.get("references", []),
        "limitations": report.get("limitations", []),
    }


@app.get("/api/model/backtest")
def model_backtest():
    """获取回测核心指标"""
    r = _get_backtest_report()
    return {k: r[k] for k in ["status", "mode", "mae", "rmse", "direction_accuracy",
        "spearman_ic", "icir", "interval_90_coverage", "strategy_sharpe",
        "strategy_sortino", "strategy_max_dd", "strategy_calmar",
        "top10_hit", "top20_hit", "trade_rate"]}


@app.get("/api/model/feature-importance")
def model_feature_importance():
    """获取特征重要性"""
    from app.domain.backtest_analyzer import _load_model_bundle
    from app.ml.features import FEATURE_COLUMNS
    bundle = _load_model_bundle(container.settings.t7_model_path)
    if bundle is None:
        return {"error": "模型未找到"}
    fi = {col: float(imp) for col, imp in zip(FEATURE_COLUMNS, bundle["models"]["p50"].feature_importances_)}
    return {"feature_importance": dict(sorted(fi.items(), key=lambda x: -x[1])[:20])}


@app.get("/api/model/charts")
def model_charts():
    """获取回测图表 base64"""
    charts_dir = Path(container.settings.sqlite_db_path).parent / "charts"
    charts: dict[str, str] = {}
    if charts_dir.exists():
        for path in sorted(charts_dir.glob("*.png")):
            charts[path.stem] = base64.b64encode(path.read_bytes()).decode("ascii")
    if charts:
        return {"charts": charts, "feature_importance": _get_backtest_report().get("feature_importance", {})}

    from app.domain.backtest_analyzer import BacktestAnalyzer
    ba = BacktestAnalyzer(container.settings.sqlite_db_path)
    full = ba.run_full_backtest(platform=container.settings.default_platform, prediction_days=7, min_samples=80)
    return {"charts": full.charts, "feature_importance": full.feature_importance}
