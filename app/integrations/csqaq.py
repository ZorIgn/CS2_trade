from __future__ import annotations

import asyncio
import re
from typing import Any
import httpx


class CSQAQClientError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code

    @property
    def reported_environment_ip(self) -> str | None:
        match = re.search(r"环境IP[:：]\s*([0-9.]+)", self.message)
        return match.group(1) if match else None


class CSQAQClient:
    def __init__(
        self,
        api_token: str | None,
        base_url: str = "https://api.csqaq.com/api/v1",
        timeout: float = 20.0,
        min_interval_seconds: float = 1.05,
    ):
        self.api_token = api_token
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.min_interval_seconds = min_interval_seconds
        self._lock = asyncio.Lock()
        self._last_request_ts = 0.0

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> Any:
        if not self.api_token:
            raise CSQAQClientError("CSQAQ_API_TOKEN is not configured.")

        async with self._lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            elapsed = now - self._last_request_ts
            if elapsed < self.min_interval_seconds:
                await asyncio.sleep(self.min_interval_seconds - elapsed)
            self._last_request_ts = loop.time()

        headers = {"ApiToken": self.api_token}
        if json is not None:
            headers["Content-Type"] = "application/json"

        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.request(
                    method,
                    f"{self.base_url}{path}",
                    headers=headers,
                    params=params,
                    json=json,
                )
            except httpx.RequestError as exc:
                raise CSQAQClientError(f"CSQAQ request failed: {exc}") from exc
            try:
                payload = response.json()
            except ValueError:
                payload = {"msg": response.text}

            if response.status_code >= 400:
                msg = payload.get("msg") if isinstance(payload, dict) else None
                raise CSQAQClientError(
                    f"CSQAQ HTTP {response.status_code}: {msg or response.reason_phrase}",
                    status_code=response.status_code,
                )

        code = payload.get("code")
        if code and int(code) >= 400:
            raise CSQAQClientError(payload.get("msg", "CSQAQ request failed."))
        return payload.get("data")

    async def bind_local_ip(self) -> Any:
        return await self._request("POST", "/sys/bind_local_ip")

    async def get_good_id(
        self, search: str, page_index: int = 1, page_size: int = 20
    ) -> Any:
        return await self._request(
            "POST",
            "/info/get_good_id",
            json={"page_index": page_index, "page_size": page_size, "search": search},
        )

    async def get_prices_by_market_hash_name(self, names: list[str]) -> Any:
        if len(names) > 50:
            raise ValueError("CSQAQ supports at most 50 marketHashName values per request.")
        return await self._request(
            "POST",
            "/goods/getPriceByMarketHashName",
            json={"marketHashNameList": names},
        )

    async def get_chart(
        self,
        good_id: str | int,
        key: str = "sell_price",
        platform: int = 1,
        period: str = "90",
        style: str = "all_style",
    ) -> Any:
        return await self._request(
            "POST",
            "/info/chart",
            json={
                "good_id": str(good_id),
                "key": key,
                "platform": platform,
                "period": period,
                "style": style,
            },
        )

    async def get_goods_template(self, page_index: int = 1, page_size: int = 1000) -> Any:
        return await self._request(
            "POST",
            "/goods/get_goods_template",
            json={"page_index": page_index, "page_size": page_size},
        )

    async def get_container_list(self) -> Any:
        return await self._request("POST", "/info/container_data_info")

    async def get_container_detail(self, container_id: int) -> Any:
        return await self._request(
            "GET", "/info/good/container_detail", params={"id": container_id}
        )

    async def get_good_detail(self, good_id: int | str) -> Any:
        return await self._request("GET", "/info/good", params={"id": good_id})
