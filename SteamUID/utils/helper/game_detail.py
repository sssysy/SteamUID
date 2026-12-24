"""商店详情缓存、steamcmd PICS 补搜与简介清洗。

只取回并缓存 AppDetailsEntry；直链挑选与文案拼装由调用方自行处理。
"""

import re
import html
import time
import asyncio
from collections.abc import Mapping, Sequence

import httpx

from gsuid_core.logger import logger

from .config import store_base, force_steamcmd_game_name
from ..api.pics import get_app_info
from ..api.cover import build_app_icon_url, build_store_asset_url
from ..api.public import get_game_details
from ..api.models.base import SteamModel
from ..api.models.store import AppDetailsEntry
from ..database.model_cache import SteamCache
from ..api.models.third_party import PicsCommon, PicsInfoResponse

_TAG = "[Steam·游戏详情]"
_LANG = "schinese"

# 缓存类型共享给封面解析，键为 appid；换名会让旧缓存失效
STORE_DETAIL_CACHE_TYPE = "store_detail"
# PICS 补搜缓存，键为 appid + 语言，换地区后不会串名
_PICS_CACHE_TYPE = "app_meta_v2"
# 补搜逐 appid 请求，分批并发避免一次打太多
_NAME_BATCH = 10

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


async def load_store_detail(appid: str, cc: str | None) -> AppDetailsEntry | None:
    """商店详情：命中缓存直接复用，未命中请求并回写；请求失败返回 None。"""
    cached = await SteamCache.get_value(STORE_DETAIL_CACHE_TYPE, appid)
    if cached:
        return AppDetailsEntry.model_validate_json(cached)

    try:
        entry = await get_game_details(appid, lang=_LANG, cc=cc, base_url=store_base())
    except (httpx.HTTPError, ValueError) as error:
        logger.warning(f"{_TAG} 商店详情查询失败 appid={appid} cc={cc}: {type(error).__name__}")
        return None

    # 只有 success + data 的结构才落缓存，避免把失败响应当成命中
    if entry.success and entry.data is not None:
        encoded = entry.model_dump_json(by_alias=True)
        await SteamCache.upsert(STORE_DETAIL_CACHE_TYPE, appid, encoded, int(time.time()))
    return entry


def clean_description(text: str) -> str:
    """去掉简介里的 HTML 标签与实体，并把连续空白压成单空格。"""
    if not text:
        return ""
    unescaped = html.unescape(text)
    return _WS_RE.sub(" ", _TAG_RE.sub("", unescaped)).strip()


def store_detail_name(detail: AppDetailsEntry | None) -> str:
    """商店详情里的游戏名；未成功或缺字段返回空串。"""
    if detail is None or not detail.success or detail.data is None:
        return ""
    return detail.data.name


class PicsMeta(SteamModel):
    """PICS 元数据：本地化游戏名、方形图标与官方横板图直链。"""

    name: str = ""
    icon_url: str = ""
    cover_url: str = ""
    preferred_cover_url: str = ""


def _pick_pics_cover_path(common: PicsCommon, lang: str, *, prefer_2x: bool) -> str:
    """按目标语言优先挑选官方横板相对路径，同语言内按需优先 2x 图。"""
    images_1x = common.header_image
    assets = common.library_assets_full
    images_2x = assets.library_header.image2x if assets is not None and assets.library_header is not None else {}
    if prefer_2x:
        candidates = (
            images_2x[lang] if lang in images_2x else "",
            images_1x[lang] if lang in images_1x else "",
            images_2x["english"] if "english" in images_2x else "",
            images_1x["english"] if "english" in images_1x else "",
        )
    else:
        candidates = (
            images_1x[lang] if lang in images_1x else "",
            images_1x["english"] if "english" in images_1x else "",
        )
    for path in candidates:
        if path:
            return path
    return ""


async def cached_pics_game_meta(appid: str, *, lang: str) -> PicsMeta | None:
    """只读 PICS 缓存；未命中返回 None，不触发网络请求。"""
    aid = appid.strip()
    if not aid.isdigit():
        return None
    cached = await SteamCache.get_value(_PICS_CACHE_TYPE, f"{aid}|{lang}")
    if not cached:
        return None
    return PicsMeta.model_validate_json(cached)


def _pics_meta(payload: PicsInfoResponse, appid: str, lang: str) -> PicsMeta:
    """从 PICS 提取本地化名、方形图标与官方封面直链；缺失项各自回落。"""
    entry = payload.data[appid] if appid in payload.data else None
    common = entry.common if entry is not None else None
    if common is None:
        return PicsMeta()

    localized = common.name_localized
    name = localized[lang] if lang in localized else common.name
    icon_url = build_app_icon_url(appid, common.icon) if common.icon else ""

    path = _pick_pics_cover_path(common, lang, prefer_2x=False)
    preferred_path = _pick_pics_cover_path(common, lang, prefer_2x=True)
    cover_url = build_store_asset_url(appid, path) if path else ""
    preferred_cover_url = build_store_asset_url(appid, preferred_path) if preferred_path else ""
    return PicsMeta(
        name=name,
        icon_url=icon_url,
        cover_url=cover_url,
        preferred_cover_url=preferred_cover_url,
    )


async def pics_game_meta(appid: str, *, lang: str) -> PicsMeta:
    """steamcmd PICS 元数据：缓存优先，未收录或请求失败返回空记录。"""
    aid = appid.strip()
    if not aid.isdigit():
        return PicsMeta()

    cache_key = f"{aid}|{lang}"
    cached = await SteamCache.get_value(_PICS_CACHE_TYPE, cache_key)
    if cached:
        return PicsMeta.model_validate_json(cached)

    try:
        payload = await get_app_info(aid)
    except (httpx.HTTPError, ValueError) as error:
        logger.warning(f"{_TAG} steamcmd 查询失败 appid={aid}: {type(error).__name__}")
        return PicsMeta()

    meta = _pics_meta(payload, aid, lang)
    if not (meta.name or meta.icon_url or meta.cover_url or meta.preferred_cover_url):
        return meta
    encoded = meta.model_dump_json()
    await SteamCache.upsert(_PICS_CACHE_TYPE, cache_key, encoded, int(time.time()))
    return meta


async def pics_game_name(appid: str, *, lang: str) -> str:
    """steamcmd PICS 里的游戏名；未收录或请求失败返回空串。"""
    meta = await pics_game_meta(appid, lang=lang)
    return meta.name


async def preferred_game_name(
    appid: str,
    *,
    fallback: str,
    lang: str,
    force: bool | None = None,
) -> str:
    """开关开启时优先取 steamcmd 译名，未命中或失败时保留调用方名称。"""
    enabled = force_steamcmd_game_name() if force is None else force
    if not enabled:
        return fallback
    return await pics_game_name(appid, lang=lang) or fallback


async def preferred_game_names(
    appids: Sequence[str],
    *,
    fallbacks: Mapping[str, str],
    lang: str,
    force: bool | None = None,
) -> dict[str, str]:
    """批量覆盖为 steamcmd 译名；开关关闭时原样返回调用方名称。"""
    ordered = list(dict.fromkeys(appid.strip() for appid in appids if appid.strip()))
    names = {appid: fallbacks[appid] for appid in ordered if appid in fallbacks}
    enabled = force_steamcmd_game_name() if force is None else force
    if not enabled:
        return names

    sem = asyncio.Semaphore(_NAME_BATCH)

    async def one(appid: str) -> str:
        async with sem:
            return await pics_game_name(appid, lang=lang)

    resolved = await asyncio.gather(*(one(appid) for appid in ordered))
    for appid, name in zip(ordered, resolved):
        if name:
            names[appid] = name
    return names


async def resolve_game_name(appid: str, *, cc: str, lang: str) -> str:
    """游戏名：商店详情优先，取不到时补搜 steamcmd PICS 名，都取不到返回空串。"""
    name = store_detail_name(await load_store_detail(appid, cc))
    return name if name else await pics_game_name(appid, lang=lang)


async def resolve_game_names(
    appids: Sequence[str],
    *,
    cc: str,
    lang: str,
    details: Mapping[str, AppDetailsEntry | None] | None = None,
) -> dict[str, str]:
    """批量解析游戏名，返回 appid 到名字的映射（只含成功项）。

    调用方已取到商店详情时经 details 传入，避免重复请求。
    """
    ordered = list(dict.fromkeys(appid.strip() for appid in appids if appid.strip()))
    if not ordered:
        return {}
    sem = asyncio.Semaphore(_NAME_BATCH)

    async def one(appid: str) -> str:
        async with sem:
            if details is not None and appid in details:
                name = store_detail_name(details[appid])
            else:
                name = store_detail_name(await load_store_detail(appid, cc))
            return name if name else await pics_game_name(appid, lang=lang)

    resolved = await asyncio.gather(*(one(appid) for appid in ordered))
    return {appid: name for appid, name in zip(ordered, resolved) if name}
