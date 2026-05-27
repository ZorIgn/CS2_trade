from __future__ import annotations

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    csqaq_api_token: str | None = None
    csqaq_whitelist_ip: str | None = None
    csqaq_base_url: str = "https://api.csqaq.com/api/v1"
    default_platform: str = "buff"
    platform_fee_bps: int = 250
    liquidity_discount_bps: int = 80
    sqlite_db_path: str = "app/storage/cs_trade.db"
    t7_model_path: str = "models/t7_lightgbm.pkl"


def get_settings() -> Settings:
    token = os.getenv("CSQAQ_API_TOKEN") or None
    return Settings(
        csqaq_api_token=token,
        csqaq_whitelist_ip=os.getenv("CSQAQ_WHITELIST_IP") or None,
        csqaq_base_url=os.getenv("CSQAQ_BASE_URL", Settings.csqaq_base_url),
        default_platform=os.getenv("DEFAULT_PLATFORM", Settings.default_platform),
        platform_fee_bps=int(os.getenv("PLATFORM_FEE_BPS", Settings.platform_fee_bps)),
        liquidity_discount_bps=int(
            os.getenv("LIQUIDITY_DISCOUNT_BPS", Settings.liquidity_discount_bps)
        ),
        sqlite_db_path=os.getenv("SQLITE_DB_PATH", Settings.sqlite_db_path),
        t7_model_path=os.getenv("T7_MODEL_PATH", Settings.t7_model_path),
    )
