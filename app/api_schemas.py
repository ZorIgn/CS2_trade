from __future__ import annotations

from pydantic import BaseModel, Field

from app.domain.enums import Rarity, RiskLevel


class RecommendationRequest(BaseModel):
    budget: float = Field(gt=0)
    target_rarity: Rarity
    platform: str = "buff"
    container_id: int | None = Field(default=None, ge=1)
    collection: str | None = None
    risk_level: RiskLevel = RiskLevel.BALANCED
    allow_special: bool = False
    min_liquidity: int = Field(default=5, ge=0)
    min_roi: float = -1.0
    max_loss_probability: float = Field(default=1.0, ge=0.0, le=1.0)
    enable_float_targeting: bool = True
    stattrak: bool = False
    limit: int = Field(default=10, ge=1, le=100)


class MaterialRequest(BaseModel):
    skin_id: str
    float_value: float
    buy_price: float
    platform: str = "buff"
    stattrak: bool = False
    liquidity: int = 0


class EvaluationRequest(BaseModel):
    recipe_id: str = "custom"
    materials: list[MaterialRequest]  # 10件普通 或 5件红皮
    risk_level: RiskLevel = RiskLevel.BALANCED
    # 如果为True，后端自动搜索产物报价和半年历史
    auto_fetch_outputs: bool = False


class CSQAQConnectionTestRequest(BaseModel):
    sample_market_hash_name: str = "AK-47 | Redline (Field-Tested)"


class CSQAQSyncContainerRequest(BaseModel):
    container_id: int
    detail_limit: int | None = Field(default=None, ge=1)
    platform: str = "buff"
    bind_ip_first: bool = True


class CSQAQSyncContainersRequest(BaseModel):
    container_limit: int = Field(default=5, ge=1, le=543)
    detail_limit: int | None = Field(default=80, ge=1)
    platform: str = "buff"
    bind_ip_first: bool = True


class CSQAQSyncTemplatesRequest(BaseModel):
    page_index: int = Field(default=1, ge=1)
    page_size: int = Field(default=500, ge=1, le=1000)
    platform: str = "buff"
    bind_ip_first: bool = True


class CSQAQSyncHistoriesRequest(BaseModel):
    limit: int = Field(default=50, ge=1)
    period: str = "90"
    platform: str = "buff"
    bind_ip_first: bool = True


class CSQAQSyncPricesRequest(BaseModel):
    limit: int | None = Field(default=500, ge=1)
    platform: str = "buff"
    bind_ip_first: bool = True


class CSQAQContainerLoadRequest(BaseModel):
    detail_limit: int | None = Field(default=None, ge=1)
    platform: str = "buff"


# ── 前端实时评估相关 ──────────────────────────────────────────

class SkinSearchRequest(BaseModel):
    """模糊搜索请求"""
    query: str = Field(min_length=1)
    limit: int = Field(default=20, ge=1, le=100)


class PriceFetchRequest(BaseModel):
    """批量拉实时报价"""
    market_hash_names: list[str] = Field(max_length=50)
    platform: str = "best"
    force_refresh: bool = True
    allow_fallback: bool = False


class MarketOpportunityRequest(BaseModel):
    """按实时价格扫描正期望候选合成组合"""
    budget: float = Field(default=2000.0, gt=0)
    target_rarity: Rarity = Rarity.COVERT
    platform: str = "best"
    collection: str | None = None
    risk_level: RiskLevel = RiskLevel.BALANCED
    wear: str = "Factory New"
    stattrak: bool = False
    cost_buffer_pct: float = Field(default=0.03, ge=0.0, le=0.30)
    min_roi: float = Field(default=0.0, ge=-1.0, le=3.0)
    max_loss_probability: float = Field(default=0.75, ge=0.0, le=1.0)
    min_liquidity: int = Field(default=0, ge=0)
    limit: int = Field(default=8, ge=1, le=30)
    candidate_limit: int = Field(default=32, ge=1, le=120)


class HistoryFetchRequest(BaseModel):
    """拉6个月历史"""
    good_id: int
    platform: str = "buff"
    period: str = "180"


class SkinInfoRequest(BaseModel):
    """查询饰品完整信息"""
    skin_id: str


class EvaluateWithFetchRequest(BaseModel):
    """前端完整评估流程：输入材料配方，自动拉产物数据"""
    recipe_id: str = "live"
    # 用户输入的材料列表: [ {skin_id, wear, buy_price?} ]
    input_items: list[MaterialRequest]
    risk_level: RiskLevel = RiskLevel.BALANCED
    # 自动拉取产物报价和历史
    auto_fetch: bool = True
