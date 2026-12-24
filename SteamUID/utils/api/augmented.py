"""Augmented Steam 历史最低价查询，只取 Steam 商店当前地区数据。"""

from collections.abc import Sequence

from .client import make_async_client, request_ok_response
from .endpoints import AUGMENTED_STORE_LOW_URL
from .models.third_party import (
    AugmentedGamePrices,
    AugmentedPricesRequest,
    AugmentedPricesResponse,
)

_TAG = "史低查询"
_STEAM_SHOP_ID = 61


async def fetch_store_lows(
    appids: Sequence[str],
    *,
    cc: str,
    proxy: str | None = None,
    timeout: float = 30.0,
) -> dict[str, AugmentedGamePrices]:
    """批量查询 Steam 商店史低；响应缺少的 appid 不伪造数据。"""
    normalized: list[int] = []
    for appid in appids:
        aid = str(appid).strip()
        if not aid.isdigit():
            raise ValueError(f"无效的 appid: {aid}")
        normalized.append(int(aid))
    if not normalized:
        return {}

    payload = AugmentedPricesRequest(
        country=cc,
        apps=normalized,
        subs=[],
        bundles=[],
        voucher=True,
        shops=[_STEAM_SHOP_ID],
    )
    body = payload.model_dump_json().encode("utf-8")
    async with make_async_client(proxy=proxy, timeout=timeout) as client:
        resp = await request_ok_response(
            client,
            "POST",
            AUGMENTED_STORE_LOW_URL,
            tag=_TAG,
            content=body,
            headers={"Content-Type": "application/json"},
            timeout=timeout,
        )

    decoded = AugmentedPricesResponse.model_validate_json(resp.content)
    prices = decoded.prices
    result: dict[str, AugmentedGamePrices] = {}
    for appid in appids:
        key = f"app/{appid}"
        if key in prices:
            result[appid] = prices[key]
    return result
