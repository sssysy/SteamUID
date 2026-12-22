"""Steam 网页端令牌工具。

只做 JWT 解析、finalizelogin 首次签发与 jwt/ajaxrefresh + settoken 续期，
凭据落库 / 会话校验由调用方处理。
"""

import os
import json
import time
from base64 import urlsafe_b64decode
from binascii import hexlify
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

import httpx

from .client import make_async_client, request_ok_response
from .models import (
    SetTokenResponse,
    AccessTokenPayload,
    AjaxRefreshResponse,
    FinalizeLoginResponse,
)
from .endpoints import (
    LOGIN_FINALIZE,
    LOGIN_AJAX_REFRESH,
    LOGIN_BASE_DEFAULT,
    STORE_BASE_DEFAULT,
)

_TAG = "账户令牌"
_LOGIN_HOST_DEFAULT = "login.steampowered.com"
_REFRESH_COOKIE_NAME = "steamRefresh_steam"
_LOGIN_COOKIE_NAME = "steamLoginSecure"


@dataclass(frozen=True)
class _TokenMeta:
    sub: str
    exp: int | None


def generate_session_id() -> str:
    """生成 24 位十六进制字符串作为 sessionid。"""
    return hexlify(os.urandom(12)).decode("ascii")


def _parse_token_meta(access_token: str) -> _TokenMeta:
    """解析 JWT payload 中的 sub 与 exp；结构异常抛 ValueError。"""
    segments = access_token.split(".")
    if len(segments) < 2:
        raise ValueError("access_token 格式异常，无法解析 JWT")

    segment = segments[1]
    padded = segment + "=" * (-len(segment) % 4)
    try:
        raw = json.loads(urlsafe_b64decode(padded).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError("access_token 解析失败") from error

    if not isinstance(raw, dict) or "sub" not in raw:
        raise ValueError("access_token 缺少 sub 字段")
    sub = raw["sub"]
    if not isinstance(sub, str) or not sub.isdigit():
        raise ValueError("access_token 的 sub 不是合法 steamid64")

    exp: int | None = None
    if "exp" in raw:
        raw_exp = raw["exp"]
        if isinstance(raw_exp, int) and not isinstance(raw_exp, bool):
            exp = raw_exp
    return _TokenMeta(sub=sub, exp=exp)


def steamid_from_access_token(access_token: str) -> str:
    """从 access_token 的 JWT payload 取 steamid64(sub)；结构异常抛 ValueError。"""
    return _parse_token_meta(access_token).sub


def is_access_token_expiring(access_token: str, *, leeway_seconds: int = 300) -> bool:
    """判断 access_token 的 JWT 是否已过期或将在 leeway_seconds 内过期。"""
    exp = _parse_token_meta(access_token).exp
    if exp is None:
        return True
    return time.time() + leeway_seconds >= exp


def _extract_cookie_token(resp: httpx.Response, cookie_name: str) -> str | None:
    """从响应 Set-Cookie 头提取指定 Cookie 的令牌主体（剥离 steamid64|| 前缀）。"""
    for header in resp.headers.get_list("set-cookie"):
        first = header.split(";", 1)[0].strip()
        if "=" not in first:
            continue
        name, value = first.split("=", 1)
        if name.strip() != cookie_name:
            continue
        decoded = unquote(value.strip())
        if not decoded:
            continue
        if "||" in decoded:
            token = decoded.split("||", 1)[1]
            return token if token else None
        return decoded
    return None


def _map_store_url(url: str, store_base_url: str) -> str:
    """无正向代理且配置了商店反代时，把商店 settoken 基址映射到反代地址。"""
    base = store_base_url.rstrip("/")
    if url.startswith(STORE_BASE_DEFAULT) and base != STORE_BASE_DEFAULT:
        return base + url[len(STORE_BASE_DEFAULT) :]
    return url


def _store_origin_headers() -> dict[str, str]:
    return {
        "Origin": STORE_BASE_DEFAULT,
        "Referer": f"{STORE_BASE_DEFAULT}/",
    }


async def _post_store_settoken(
    client: httpx.AsyncClient,
    url: str,
    params: dict[str, str],
    *,
    store_base_url: str,
    timeout: float,
) -> str:
    """调用商店 /login/settoken 校验 result==1 并提取新签发的 access_token。"""
    resp = await request_ok_response(
        client,
        "POST",
        _map_store_url(url, store_base_url),
        tag=_TAG,
        data=params,
        headers=_store_origin_headers(),
        timeout=timeout,
    )
    payload: SetTokenResponse = resp.json()
    if "result" not in payload or payload["result"] != 1:
        raise ValueError("Steam settoken 签发商店会话失败")

    token = _extract_cookie_token(resp, _LOGIN_COOKIE_NAME)
    if token is None:
        raise ValueError("Steam settoken 未下发 steamLoginSecure")
    return token


async def finalize_web_login(
    refresh_token: str,
    steamid: str,
    session_id: str,
    *,
    login_base_url: str = LOGIN_BASE_DEFAULT,
    store_base_url: str = STORE_BASE_DEFAULT,
    proxy: str | None = None,
    timeout: float = 15.0,
) -> AccessTokenPayload:
    """登录完成后走 finalizelogin → store settoken，换取正式 web:store access_token。"""
    finalize_url = f"{login_base_url.rstrip('/')}{LOGIN_FINALIZE}"
    async with make_async_client(proxy=proxy, timeout=timeout) as client:
        resp = await request_ok_response(
            client,
            "POST",
            finalize_url,
            tag=_TAG,
            data={
                "nonce": refresh_token,
                "sessionid": session_id,
                "redir": f"{STORE_BASE_DEFAULT}/login/",
            },
            headers=_store_origin_headers(),
            timeout=timeout,
        )
        rotated = _extract_cookie_token(resp, _REFRESH_COOKIE_NAME)
        body: FinalizeLoginResponse = resp.json()
        if "transfer_info" not in body or not body["transfer_info"]:
            raise ValueError("Steam finalizelogin 缺少 transfer_info")

        store_url = ""
        store_params: dict[str, str] | None = None
        for entry in body["transfer_info"]:
            if "url" in entry and entry["url"].startswith(f"{STORE_BASE_DEFAULT}/") and "params" in entry:
                store_url = entry["url"]
                store_params = dict(entry["params"])
                break
        if not store_url or store_params is None:
            raise ValueError("Steam finalizelogin 未返回商店 settoken 目标")

        # settoken 必须补齐 steamID，否则服务端返回 result=8(InvalidParam)
        target_steamid = body["steamID"] if "steamID" in body and body["steamID"] else steamid
        store_params["steamID"] = target_steamid
        access_token = await _post_store_settoken(
            client,
            store_url,
            store_params,
            store_base_url=store_base_url,
            timeout=timeout,
        )

    result: AccessTokenPayload = {"access_token": access_token}
    if rotated is not None and rotated != refresh_token:
        result["refresh_token"] = rotated
    return result


async def refresh_web_access_token(
    refresh_token: str,
    steamid: str,
    *,
    login_base_url: str = LOGIN_BASE_DEFAULT,
    store_base_url: str = STORE_BASE_DEFAULT,
    proxy: str | None = None,
    timeout: float = 15.0,
) -> AccessTokenPayload:
    """模拟 Steam 网页端 jwt/ajaxrefresh → store settoken 续期 access_token。

    若响应头顺带轮换 steamRefresh_steam，调用方必须覆盖落库。
    """
    login_base = login_base_url.rstrip("/")
    login_host = urlparse(login_base).hostname or _LOGIN_HOST_DEFAULT
    refresh_url = f"{login_base}{LOGIN_AJAX_REFRESH}"

    async with make_async_client(proxy=proxy, timeout=timeout) as client:
        client.cookies.set(
            _REFRESH_COOKIE_NAME,
            f"{steamid}%7C%7C{refresh_token}",
            domain=login_host,
            path="/",
        )
        resp = await request_ok_response(
            client,
            "POST",
            refresh_url,
            tag=_TAG,
            data={"redir": f"{STORE_BASE_DEFAULT}/"},
            headers=_store_origin_headers(),
            timeout=timeout,
        )
        rotated = _extract_cookie_token(resp, _REFRESH_COOKIE_NAME)
        body: AjaxRefreshResponse = resp.json()
        if "success" not in body or not body["success"] or "login_url" not in body or not body["login_url"]:
            raise ValueError("Steam ajaxrefresh 续期失败")

        settoken_params: dict[str, str] = {}
        if "steamID" in body:
            settoken_params["steamID"] = body["steamID"]
        if "nonce" in body:
            settoken_params["nonce"] = body["nonce"]
        if "auth" in body:
            settoken_params["auth"] = body["auth"]
        if "redir" in body:
            settoken_params["redir"] = body["redir"]

        access_token = await _post_store_settoken(
            client,
            body["login_url"],
            settoken_params,
            store_base_url=store_base_url,
            timeout=timeout,
        )

    result: AccessTokenPayload = {"access_token": access_token}
    if rotated is not None and rotated != refresh_token:
        result["refresh_token"] = rotated
    return result
