from __future__ import annotations

from pydantic import BaseModel, Field, SecretStr
from app.domain.enums import Rarity, RiskLevel


class RecommendationRequest(BaseModel):
    budget: float = Field(gt=0)
    target_rarity: Rarity
    platform: str = "buff"
    risk_level: RiskLevel = RiskLevel.BALANCED
    allow_special: bool = False
    min_liquidity: int = Field(default=5, ge=0)
    min_roi: float = 0.0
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
    materials: list[MaterialRequest]
    risk_level: RiskLevel = RiskLevel.BALANCED


class CSQAQCredentials(BaseModel):
    api_key: SecretStr = Field(description="CSQAQ ApiToken. Used only for this request.")
    whitelist_ip: str | None = Field(
        default=None,
        description="The IP shown or configured in the user's CSQAQ whitelist.",
    )


class CSQAQCredentialTestRequest(BaseModel):
    credentials: CSQAQCredentials | None = None
    sample_market_hash_name: str = "AK-47 | Redline (Field-Tested)"


class CSQAQSyncContainerRequest(BaseModel):
    credentials: CSQAQCredentials | None = None
    container_id: int
    detail_limit: int | None = Field(default=80, ge=1)
    platform: str = "buff"


class CSQAQSyncContainersRequest(BaseModel):
    credentials: CSQAQCredentials | None = None
    container_limit: int = Field(default=5, ge=1)
    detail_limit: int | None = Field(default=80, ge=1)
    platform: str = "buff"


class CSQAQSyncHistoriesRequest(BaseModel):
    credentials: CSQAQCredentials | None = None
    limit: int = Field(default=50, ge=1)
    period: str = "90"
    platform: str = "buff"
