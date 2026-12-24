"""游戏封面解析：商店封面 -> steamcmd PICS 官方图 -> SteamGridDB 社区封面。

命中后把图片落 img_cache，并返回文件名与可复用的 PICS 译名。
"""

import time
import asyncio
from dataclasses import dataclass
from collections.abc import Sequence

import httpx

from gsuid_core.logger import logger

from .config import force_steamcmd_game_name
from ..api.cover import fetch_griddb_grids, get_official_cover_url, fetch_griddb_grids_batch
from ..downloader import download
from .game_detail import pics_game_meta, load_store_detail, cached_pics_game_meta
from ..database.model_cache import SteamCache
from ..api.models.third_party import GridDbGrid, GridDbBatchEntry, GridDbGridsResponse

_TAG = "[Steam·游戏封面]"
_CACHE_TYPE = "game_cover"
_GRIDDB_CACHE_TYPE = "griddb_cover"

# 商店详情逐游戏请求，分批并发避免一次打太多
_DETAIL_CHUNK = 10
# GridDB 批量查询单请求携带的游戏数上限
_GRIDDB_BATCH_SIZE = 50
# PICS 只有单 appid 接口，回退时按并发上限逐个补
_PICS_BATCH = 10


@dataclass(frozen=True)
class CoverResolution:
    """封面文件名与 PICS 本地化游戏名；未回退 steamcmd 时名字为空串。"""

    image_name: str
    game_name: str = ""


async def download_image_name(url: str) -> str:
    """落地单张图片并返回 img_cache 文件名；空地址或下载失败返回空串。"""
    if not url.strip():
        return ""
    try:
        path = await download(url, kind="image")
    except httpx.HTTPError as error:
        logger.warning(f"{_TAG} 图片下载失败: {type(error).__name__}")
        return ""
    return path.name if path is not None else ""


async def _store_header(appid: str, cc: str | None) -> str:
    """商店详情的 header_image 直链；接口异常、未成功或缺字段都返回空串。"""
    entry = await load_store_detail(appid, cc)
    if entry is None or not entry.success or entry.data is None:
        return ""
    return entry.data.header_image


async def _pics_cover(appid: str, lang: str, *, prefer_2x: bool) -> str:
    """steamcmd PICS 的官方横板直链；未收录或请求失败返回空串。"""
    meta = await pics_game_meta(appid, lang=lang)
    if prefer_2x:
        return meta.preferred_cover_url or meta.cover_url
    return meta.cover_url


async def _pics_cover_urls(appids: Sequence[str], lang: str, *, prefer_2x: bool) -> list[str]:
    """并发取 PICS 横板直链，返回与入参对齐的列表；未收录的位置回落空串。"""
    if not appids:
        return []
    sem = asyncio.Semaphore(_PICS_BATCH)

    async def one(appid: str) -> str:
        async with sem:
            return await _pics_cover(appid, lang, prefer_2x=prefer_2x)

    return list(await asyncio.gather(*(one(appid) for appid in appids)))


async def resolve_pics_cover_names(appids: Sequence[str], *, lang: str) -> dict[str, str]:
    """批量优先走 steamcmd PICS 解析并下载 2x 封面，返回成功项映射。"""
    ordered = list(dict.fromkeys(appid.strip() for appid in appids if appid.strip()))
    if not ordered:
        return {}
    pics_urls = await _pics_cover_urls(ordered, lang, prefer_2x=True)
    names: dict[str, str] = {}
    for appid, name in zip(ordered, await _download_names(pics_urls)):
        if name:
            names[appid] = name
    return names


def _first_grid_url(payload: GridDbGridsResponse) -> str:
    """取候选里的首个直链，保持接口默认的票数排序。"""
    for grid in payload.data:
        if grid.url:
            return grid.url
    return ""


async def _griddb_cover(appid: str, api_key: str) -> str:
    """SteamGridDB 最高票横板图直链；接口异常或无结果返回空串。"""
    cached = await SteamCache.get_value(_GRIDDB_CACHE_TYPE, appid)
    if cached:
        return _first_grid_url(GridDbGridsResponse.model_validate_json(cached))

    try:
        payload = await fetch_griddb_grids(appid, api_key=api_key)
    except (httpx.HTTPError, ValueError) as error:
        logger.warning(f"{_TAG} GridDB 查询失败 appid={appid}: {type(error).__name__}")
        return ""
    url = _first_grid_url(payload)
    if not url:
        return ""
    encoded = payload.model_dump_json(by_alias=True)
    await SteamCache.upsert(_GRIDDB_CACHE_TYPE, appid, encoded, int(time.time()))
    return url


async def resolve_cover(
    appid: str,
    *,
    country: str,
    lang: str,
    griddb_key: str,
    force_steamcmd: bool | None = None,
) -> CoverResolution:
    """惰性回退解析封面与 PICS 译名；开启强制 steamcmd 时优先取其 2x 封面。"""
    aid = appid.strip()
    if not aid:
        return CoverResolution(image_name="")

    prefer_pics = force_steamcmd_game_name() if force_steamcmd is None else force_steamcmd
    cache_key = f"{aid}|{lang}|steamcmd" if prefer_pics else aid
    cached = await SteamCache.get_value(_CACHE_TYPE, cache_key)
    if cached:
        image_name = await download_image_name(cached)
        if image_name:
            cached_meta = await cached_pics_game_meta(aid, lang=lang)
            game_name = ""
            if cached_meta is not None:
                matched = (
                    cached in (cached_meta.preferred_cover_url, cached_meta.cover_url)
                    if prefer_pics
                    else cached_meta.cover_url == cached
                )
                if matched:
                    game_name = cached_meta.name
            return CoverResolution(image_name, game_name)

    pics_name = ""
    if prefer_pics:
        pics_meta = await pics_game_meta(aid, lang=lang)
        pics_name = pics_meta.name
        candidates = dict.fromkeys(url for url in (pics_meta.preferred_cover_url, pics_meta.cover_url) if url)
        for pics_cover in candidates:
            pics_image_name = await download_image_name(pics_cover)
            if pics_image_name:
                await SteamCache.upsert(_CACHE_TYPE, cache_key, pics_cover, int(time.time()))
                return CoverResolution(pics_image_name, pics_name)

    store_url = await _store_header(aid, country.strip() or None)
    store_name = await download_image_name(store_url)
    if store_name:
        await SteamCache.upsert(_CACHE_TYPE, cache_key, store_url, int(time.time()))
        return CoverResolution(store_name, pics_name)

    if not prefer_pics:
        pics_meta = await pics_game_meta(aid, lang=lang)
        pics_name = pics_meta.name
        if pics_meta.cover_url:
            pics_cover = pics_meta.cover_url
            pics_image_name = await download_image_name(pics_cover)
            if pics_image_name:
                await SteamCache.upsert(_CACHE_TYPE, cache_key, pics_cover, int(time.time()))
                return CoverResolution(pics_image_name, pics_name)

    if griddb_key:
        grid_url = await _griddb_cover(aid, griddb_key)
        grid_image_name = await download_image_name(grid_url)
        if grid_image_name:
            await SteamCache.upsert(_CACHE_TYPE, cache_key, grid_url, int(time.time()))
            return CoverResolution(grid_image_name, pics_name)

    return CoverResolution(image_name="", game_name=pics_name)


async def resolve_cover_name(
    appid: str,
    *,
    country: str,
    lang: str,
    griddb_key: str,
    force_steamcmd: bool | None = None,
) -> str:
    """只取封面文件名；译名由 resolve_cover 的调用方按需复用。"""
    resolved = await resolve_cover(
        appid,
        country=country,
        lang=lang,
        griddb_key=griddb_key,
        force_steamcmd=force_steamcmd,
    )
    return resolved.image_name


async def _download_names(urls: Sequence[str]) -> list[str]:
    """并发落盘一批封面，返回与入参对齐的文件名；失败位为空串。"""
    paths = await download(list(urls), kind="image")
    return [path.name if path is not None else "" for path in paths]


def _first_grid_url_of(grids: Sequence[GridDbGrid]) -> str:
    """取候选里的首个直链，保持接口默认的票数排序。"""
    for grid in grids:
        if grid.url:
            return grid.url
    return ""


async def _griddb_cover_urls(appids: Sequence[str], api_key: str) -> list[str]:
    """批量取 GridDB 最高票封面直链；未收录或响应错位的位置回落空串。"""
    try:
        entries: list[GridDbBatchEntry] = await fetch_griddb_grids_batch(appids, api_key=api_key)
    except (httpx.HTTPError, ValueError) as error:
        logger.warning(f"{_TAG} GridDB 批量查询失败: {type(error).__name__}")
        return ["" for _ in appids]

    # 条目与请求顺序对齐，数量不符时无法安全映射到 appid
    if len(entries) != len(appids):
        logger.warning(f"{_TAG} GridDB 批量返回数量与请求不一致 请求={len(appids)} 返回={len(entries)}")
        return ["" for _ in appids]

    urls: list[str] = []
    for entry in entries:
        if entry.status != 200:
            urls.append("")
            continue
        urls.append(_first_grid_url_of(entry.data))
    return urls


async def resolve_cover_names(
    appids: Sequence[str],
    *,
    country: str,
    lang: str,
    griddb_key: str,
    force_steamcmd: bool | None = None,
) -> dict[str, str]:
    """批量解析封面并落 img_cache，返回 appid 到文件名的映射（只含成功项）。

    默认回退：官方 CDN -> 商店详情 header_image -> PICS 官方图 -> SteamGridDB。
    开启强制 steamcmd 时先取 PICS 2x 官方图，未命中再走上述顺序。
    """
    ordered = list(dict.fromkeys(appid.strip() for appid in appids if appid.strip()))
    if not ordered:
        return {}

    prefer_pics = force_steamcmd_game_name() if force_steamcmd is None else force_steamcmd
    names: dict[str, str] = {}
    if prefer_pics:
        names.update(await resolve_pics_cover_names(ordered, lang=lang))

    remaining = [appid for appid in ordered if appid not in names]
    official = {appid: get_official_cover_url(appid, "header") for appid in remaining}
    if remaining:
        for appid, name in zip(remaining, await _download_names([official[a] for a in remaining])):
            if name:
                names[appid] = name

    remaining = [appid for appid in ordered if appid not in names]
    cc = country.strip() or None
    for start in range(0, len(remaining), _DETAIL_CHUNK):
        chunk = remaining[start : start + _DETAIL_CHUNK]
        details = await asyncio.gather(*(_store_header(appid, cc) for appid in chunk))
        # 详情接口返回的常与官方直链同址，同址不再重复下载
        candidates = [url if url != official[appid] else "" for appid, url in zip(chunk, details)]
        for appid, name in zip(chunk, await _download_names(candidates)):
            if name:
                names[appid] = name

    if not prefer_pics:
        remaining = [appid for appid in ordered if appid not in names]
        if remaining:
            pics_urls = await _pics_cover_urls(remaining, lang, prefer_2x=False)
            for appid, name in zip(remaining, await _download_names(pics_urls)):
                if name:
                    names[appid] = name

    remaining = [appid for appid in ordered if appid not in names]
    if griddb_key and remaining:
        for start in range(0, len(remaining), _GRIDDB_BATCH_SIZE):
            chunk = remaining[start : start + _GRIDDB_BATCH_SIZE]
            urls = await _griddb_cover_urls(chunk, griddb_key)
            for appid, name in zip(chunk, await _download_names(urls)):
                if name:
                    names[appid] = name

    return names
