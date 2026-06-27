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
        for pattern in [
            r"环境IP[:：\s]+([0-9.]+)",
            r"当前绑定IP为[:：\s]+([0-9.]+)",
            r"IP[:：\s]+([0-9.]+)",
        ]:
            match = re.search(pattern, self.message)
            if match:
                return match.group(1)
        return None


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
        self._bind_lock = asyncio.Lock()
        self._last_request_ts = 0.0
        self._http_client: httpx.AsyncClient | None = None
        self._last_bind_ts = 0.0
        self._last_bind_message: str | None = None
        self._last_bind_error: str | None = None

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
        require_token: bool = True,
        accepted_business_codes: set[int] | None = None,
        auto_bind_retry: bool = True,
    ) -> Any:
        if require_token and not self.api_token:
            raise CSQAQClientError("CSQAQ_API_TOKEN is not configured.")

        payload, response = await self._send(method, path, params=params, json=json)
        if (
            auto_bind_retry
            and response.status_code >= 400
            and _looks_like_ip_mismatch(_payload_message(payload, response))
        ):
            await self.ensure_bound(force=True)
            payload, response = await self._send(method, path, params=params, json=json)

        if response.status_code >= 400:
            msg = _payload_message(payload, response)
            raise CSQAQClientError(
                f"CSQAQ HTTP {response.status_code}: {msg}",
                status_code=response.status_code,
            )

        if not isinstance(payload, dict):
            return payload

        code = payload.get("code")
        if code is not None:
            try:
                numeric_code = int(code)
            except (TypeError, ValueError):
                numeric_code = 200
            accepted = accepted_business_codes or {200}
            if numeric_code >= 400 and numeric_code not in accepted:
                detail = payload.get("data") or payload.get("msg") or "CSQAQ request failed."
                if auto_bind_retry and _looks_like_ip_mismatch(str(detail)):
                    await self.ensure_bound(force=True)
                    return await self._request(
                        method,
                        path,
                        params=params,
                        json=json,
                        require_token=require_token,
                        accepted_business_codes=accepted_business_codes,
                        auto_bind_retry=False,
                    )
                raise CSQAQClientError(str(detail), status_code=numeric_code)
        return payload.get("data", payload)

    async def _send(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: dict[str, Any] | None = None,
    ) -> tuple[Any, httpx.Response]:
        async with self._lock:
            loop = asyncio.get_running_loop()
            now = loop.time()
            elapsed = now - self._last_request_ts
            if elapsed < self.min_interval_seconds:
                await asyncio.sleep(self.min_interval_seconds - elapsed)
            self._last_request_ts = loop.time()

        headers = {}
        if self.api_token:
            headers["ApiToken"] = self.api_token
        if json is not None:
            headers["Content-Type"] = "application/json"

        client = self._get_http_client()
        payload: Any = None
        response: httpx.Response | None = None
        for attempt in range(4):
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
            if response.status_code != 429 or attempt == 3:
                break
            await asyncio.sleep(5 * (attempt + 1))

        if response is None:
            raise CSQAQClientError("CSQAQ request failed: no response.")
        return payload, response

    async def bind_local_ip(self) -> Any:
        data = await self._request(
            "POST",
            "/sys/bind_local_ip",
            accepted_business_codes={200, 429},
            auto_bind_retry=False,
        )
        message = str(data)
        self._last_bind_message = message
        self._last_bind_error = None
        if not _looks_like_bind_rate_limit(message):
            self._last_bind_ts = asyncio.get_running_loop().time()
        return data

    async def ensure_bound(self, *, force: bool = False) -> str | None:
        if not self.api_token:
            return None
        loop = asyncio.get_running_loop()
        now = loop.time()
        if not force and self._last_bind_ts and now - self._last_bind_ts < 55:
            return self._last_bind_message

        async with self._bind_lock:
            now = loop.time()
            if not force and self._last_bind_ts and now - self._last_bind_ts < 55:
                return self._last_bind_message
            if self._last_bind_ts:
                wait_seconds = 31 - (now - self._last_bind_ts)
                if wait_seconds > 0:
                    await asyncio.sleep(wait_seconds)
            try:
                message = str(await self.bind_local_ip())
                if _looks_like_bind_rate_limit(message):
                    await asyncio.sleep(31)
                    message = str(await self.bind_local_ip())
                self._last_bind_message = message
                self._last_bind_error = None
                return message
            except Exception as exc:
                self._last_bind_error = str(exc)
                raise

    @property
    def last_bind_message(self) -> str | None:
        return self._last_bind_message

    @property
    def last_bind_error(self) -> str | None:
        return self._last_bind_error

    async def aclose(self) -> None:
        if self._http_client is not None:
            await self._http_client.aclose()
            self._http_client = None

    def _get_http_client(self) -> httpx.AsyncClient:
        if self._http_client is None:
            self._http_client = httpx.AsyncClient(timeout=self.timeout)
        return self._http_client

    async def get_current_data(self, data_type: str = "init") -> Any:
        return await self._request("GET", "/current_data", params={"type": data_type})

    async def get_index_detail(self, sub_id: int | str) -> Any:
        return await self._request("GET", "/sub_data", params={"id": sub_id})

    async def get_index_kline(self, sub_id: int | str, period: str = "90") -> Any:
        return await self._request("GET", "/sub/kline", params={"id": sub_id, "period": period})

    async def get_all_goods_id(self) -> Any:
        return await self._request("POST", "/goods/get_all_goods_id")

    async def get_all_goods_info(self) -> Any:
        return await self._request("POST", "/goods/get_all_goods_info")

    async def get_all_goods_rank(self) -> Any:
        return await self._request("POST", "/goods/get_all_goods_rank")

    async def get_good_id(
        self, search: str, page_index: int = 1, page_size: int = 20
    ) -> Any:
        return await self._request(
            "POST",
            "/info/get_good_id",
            json={"page_index": page_index, "page_size": page_size, "search": search},
        )

    async def search_suggest(self, text: str) -> Any:
        return await self._request("GET", "/search/suggest", params={"text": text})

    async def get_good_detail(self, good_id: int | str) -> Any:
        return await self._request("GET", "/info/good", params={"id": good_id})

    async def get_goods_statistic(self, good_id: int | str) -> Any:
        return await self._request("GET", "/info/good/statistic", params={"id": good_id})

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
        period: int | str = 90,
        style: str = "all_style",
    ) -> Any:
        return await self._request(
            "POST",
            "/info/chart",
            json={
                "good_id": int(good_id),
                "key": key,
                "platform": platform,
                "period": int(period),
                "style": style,
            },
        )

    async def get_chart_all(
        self,
        good_id: str | int,
        key: str = "sell_price",
        platform: int = 1,
        period: str = "90",
    ) -> Any:
        return await self._request(
            "POST",
            "/info/simple/chartAll",
            json={"good_id": str(good_id), "key": key, "platform": platform, "period": period},
        )

    async def get_goods_template(self, page_index: int = 1, page_size: int = 1000) -> Any:
        return await self._request(
            "POST",
            "/goods/get_goods_template",
            json={"page_index": page_index, "page_size": page_size},
        )

    async def get_popular_goods(self) -> Any:
        return await self._request("POST", "/info/get_popular_goods")

    async def get_rank_list(self, page_index: int = 1, page_size: int = 100, **filters: Any) -> Any:
        payload = {"page_index": page_index, "page_size": page_size, **filters}
        return await self._request("POST", "/info/get_rank_list", json=payload)

    async def get_page_list(self, page_index: int = 1, page_size: int = 100, **filters: Any) -> Any:
        payload = {"page_index": page_index, "page_size": page_size, **filters}
        return await self._request("POST", "/info/get_page_list", json=payload)

    async def get_series_list(self) -> Any:
        return await self._request("POST", "/info/get_series_list")

    async def get_series_detail(self, series_id: int | str) -> Any:
        return await self._request("GET", "/info/get_series_detail", params={"series_id": series_id})

    async def get_exchange_detail(self) -> Any:
        return await self._request("POST", "/info/exchange_detail")

    async def get_case_stats(self) -> Any:
        return await self._request("GET", "/stat/case")

    async def get_case_roi(self) -> Any:
        return await self._request("POST", "/info/roi")

    async def get_case_roi_detail(self, case_id: int | str) -> Any:
        return await self._request("GET", "/info/roi_detail", params={"case_id": case_id})

    async def get_case_chart(self, case_id: int | str, period: str = "90") -> Any:
        return await self._request(
            "POST", "/stat/case/chart", json={"case_id": str(case_id), "period": period}
        )

    async def get_container_list(self) -> Any:
        return await self._request("POST", "/info/container_data_info")

    async def get_container_detail(self, container_id: int) -> Any:
        return await self._request(
            "GET", "/info/good/container_detail", params={"id": container_id}
        )


def _payload_message(payload: Any, response: httpx.Response) -> str:
    if isinstance(payload, dict):
        for key in ("data", "msg", "message", "detail"):
            value = payload.get(key)
            if isinstance(value, str) and value:
                return value
        msg = payload.get("msg")
        if msg:
            return str(msg)
    if isinstance(payload, str) and payload:
        return payload
    if response.text:
        return response.text
    return response.reason_phrase


def _looks_like_ip_mismatch(message: str) -> bool:
    return "环境IP" in message and ("绑定" in message or "不符" in message)


def _looks_like_bind_rate_limit(message: str) -> bool:
    return "频率" in message and ("30" in message or "过快" in message)
