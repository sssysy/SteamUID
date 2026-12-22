"""账号凭据取用：读库取 access_token、JWT 临期主动续期、并发加锁与 401/403 重试。"""

import json
import time
import asyncio
from typing import TypeVar
from collections.abc import Callable, Awaitable

import httpx

from gsuid_core.logger import logger

from .config import store_base
from ..api.auth import (
    generate_session_id,
    is_access_token_expiring,
    refresh_web_access_token,
)
from ..database.model_auth import SteamAuth

_TAG = "[Steam·账户令牌]"

_T = TypeVar("_T")

# 按 steamid64 串行化续期，避免并发触发多次 ajaxrefresh 造成轮换竞态
_renew_locks: dict[str, asyncio.Lock] = {}


def _lock_for(steamid64: str) -> asyncio.Lock:
    if steamid64 not in _renew_locks:
        _renew_locks[steamid64] = asyncio.Lock()
    return _renew_locks[steamid64]


def _token_needs_refresh(access_token: str) -> bool:
    """令牌为空或 JWT 临近过期视为需要续期。"""
    return not access_token or is_access_token_expiring(access_token)


async def renew_access_token(
    steamid64: str,
    *,
    failed_token: str | None = None,
) -> str | None:
    """用 refresh_token 走网页端 ajaxrefresh + settoken 换新并回写，失败返回 None。

    传入 failed_token 时，若加锁后发现库内令牌已被其它协程更新且未过期则直接复用。
    """
    async with _lock_for(steamid64):
        account = await SteamAuth.get_account(steamid64)
        if account is None:
            return None

        if (
            failed_token is not None
            and account.access_token
            and account.access_token != failed_token
            and not _token_needs_refresh(account.access_token)
        ):
            return account.access_token

        if not account.refresh_token:
            return None

        try:
            payload = await refresh_web_access_token(
                account.refresh_token,
                steamid64,
                store_base_url=store_base(),
            )
        except (httpx.HTTPError, ValueError) as error:
            logger.warning(f"{_TAG} 刷新 access_token 失败 steamid={steamid64}: {type(error).__name__}")
            return None

        if "access_token" not in payload or not payload["access_token"]:
            logger.warning(f"{_TAG} 刷新返回缺少 access_token steamid={steamid64}")
            return None

        new_access_token = payload["access_token"]
        # 轮换出来的 refresh_token 必须立刻落库，旧的一旦被服务端替换就会失效
        rotated = account.refresh_token
        if "refresh_token" in payload and payload["refresh_token"]:
            rotated = payload["refresh_token"]
            logger.info(f"{_TAG} refresh_token 已轮换 steamid={steamid64}")

        session_id = account.session_id or generate_session_id()
        cookies = {
            "sessionid": session_id,
            "steamLoginSecure": f"{steamid64}||{new_access_token}",
        }
        await SteamAuth.upsert_account(
            steamid64=steamid64,
            account_name=account.account_name,
            access_token=new_access_token,
            refresh_token=rotated,
            session_id=session_id,
            cookies_json=json.dumps(cookies),
            updated_at=int(time.time()),
        )
        return new_access_token


async def get_access_token(steamid64: str) -> str | None:
    """取有效 access_token；缺失或 JWT 临期时先主动续期，失败返回 None。"""
    account = await SteamAuth.get_account(steamid64)
    if account is None:
        return None
    if not _token_needs_refresh(account.access_token):
        return account.access_token
    return await renew_access_token(steamid64, failed_token=account.access_token or None)


async def get_valid_store_account(steamid64: str) -> SteamAuth | None:
    """取可直接用于商店会话的账号行；access_token 缺失或临期时先主动续期。"""
    account = await SteamAuth.get_account(steamid64)
    if account is None:
        return None
    if not account.access_token and not account.refresh_token:
        return None

    if _token_needs_refresh(account.access_token) or not account.session_id:
        if await renew_access_token(steamid64, failed_token=account.access_token or None) is None:
            return None
        account = await SteamAuth.get_account(steamid64)

    if account is None or not account.session_id or not account.access_token:
        return None
    return account


def _is_unauthorized(error: httpx.HTTPStatusError) -> bool:
    """401/403 视为凭据失效；其余状态码交给调用方的错误边界处理。"""
    return error.response.status_code in (401, 403)


async def run_with_token(
    steamid64: str,
    call: Callable[[str], Awaitable[_T]],
) -> _T | None:
    """用该账号凭据执行调用：临期先主动续期，401/403 换新后重试一次，仍失败返回 None。

    需要区分「未登录」与「授权失效」的调用方，先自行判断账号是否存有凭据。
    """
    token = await get_access_token(steamid64)
    if token is None:
        return None

    try:
        return await call(token)
    except httpx.HTTPStatusError as error:
        if not _is_unauthorized(error):
            raise
        logger.warning(f"{_TAG} 凭据调用未授权，尝试刷新 steamid={steamid64}")

    renewed = await renew_access_token(steamid64, failed_token=token)
    if renewed is None:
        return None
    try:
        return await call(renewed)
    except httpx.HTTPStatusError as error:
        if not _is_unauthorized(error):
            raise
        logger.warning(f"{_TAG} 刷新后仍未授权 steamid={steamid64}")
        return None
