"""steamcmd.net PICS 公开元数据查询。

第三方 JSON 随用随请求，不落盘；字段提取由调用方处理。
"""

from dataclasses import dataclass

from .client import make_async_client, request_ok_response
from .endpoints import STEAMCMD_INFO_URL
from .models.third_party import PicsInfoResponse

_TAG = "构建信息"


@dataclass(frozen=True)
class AppBuildMeta:
    """app 的最新公开构建：公开分支 buildid 与 depot id -> 公开 manifest gid。"""

    buildid: str
    depot_manifests: dict[str, str]


async def get_app_info(
    appid: str,
    *,
    proxy: str | None = None,
    timeout: float = 20.0,
) -> PicsInfoResponse:
    """取 app 的 PICS 元数据原始响应。"""
    aid = str(appid).strip()
    if not aid.isdigit():
        raise ValueError(f"无效的 appid: {aid}")

    url = STEAMCMD_INFO_URL.format(appid=aid)
    async with make_async_client(proxy=proxy, timeout=timeout) as client:
        resp = await request_ok_response(client, "GET", url, tag=_TAG, timeout=timeout)

    return PicsInfoResponse.model_validate_json(resp.content)


async def get_app_build_meta(
    appid: str,
    *,
    proxy: str | None = None,
    timeout: float = 20.0,
) -> AppBuildMeta:
    """从 PICS 元数据提取最新公开构建；共享 depot 不属于本 app，不参与伪造。"""
    aid = str(appid).strip()
    payload = await get_app_info(aid, proxy=proxy, timeout=timeout)

    if aid not in payload.data:
        raise ValueError(f"steamcmd 未返回 app {aid} 的数据")
    entry = payload.data[aid]

    if entry.depots is None:
        raise ValueError(f"app {aid} 缺少 depots 字段")
    depots = entry.depots

    if "public" not in depots.branches:
        raise ValueError(f"app {aid} 缺少公开分支信息")
    buildid = depots.branches["public"].buildid
    if not buildid:
        raise ValueError(f"app {aid} 的公开分支缺少 buildid")

    manifests: dict[str, str] = {}
    for depot_id, depot in depots.entries.items():
        if depot.sharedinstall is not None or depot.depotfromapp is not None:
            continue
        if "public" not in depot.manifests:
            continue
        gid = depot.manifests["public"].gid
        if gid:
            manifests[depot_id] = gid

    return AppBuildMeta(buildid=buildid, depot_manifests=manifests)
