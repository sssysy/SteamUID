"""SteamUID 统一启动入口：启动前数据迁移与启动后接口自检。"""

import time

import httpx

from gsuid_core.logger import logger
from gsuid_core.server import on_core_start, on_core_start_before

from .key_pool import has_api_key
from .api.public import get_server_info
from ..steam_config import SteamConfig
from .helper.config import api_base
from .database.model_bind import SteamUserBind

_TAG = "[Steam·启动自检]"
_MIGRATE_TAG = "[Steam·数据迁移]"
_registered = False


async def _migrate_legacy_binds() -> None:
    """启动前从旧 steambind 去重合并迁入 steamuserbind，避免与业务并发读写。"""
    result = await SteamUserBind.migrate_from_legacy()
    if result.skipped:
        return
    if result.migrated or result.merged or result.conflicts:
        logger.info(
            f"{_MIGRATE_TAG} 全局绑定迁移完成：迁入 {result.migrated} 条、"
            f"同人合并 {result.merged} 条、异人冲突覆盖 {result.conflicts} 条"
        )


async def _api_key_startup_check() -> None:
    """Key 缺失只提示不中断启动，依赖 Key 的功能在调用时各自报错。"""
    if has_api_key(SteamConfig.get_config("SteamAPIKey").data):
        return
    logger.error(f"{_TAG} 未检测到 Steam API Key，用户状态轮询等依赖 Key 的功能不可用，请在控制台配置")


async def _api_connectivity_startup_check() -> None:
    """探测配置的 API 基址并打出延迟，失败只记录日志、不中断启动。"""
    base = api_base()
    started = time.perf_counter()
    try:
        await get_server_info(base_url=base)
    except (httpx.HTTPError, ValueError) as error:
        # 反代配错时可能返回非 JSON 页面，这里只报告失败原因，不中断启动
        reason = (
            f"HTTP {error.response.status_code}" if isinstance(error, httpx.HTTPStatusError) else type(error).__name__
        )
        logger.error(f"{_TAG} Steam API 连通性检测失败: {reason} ({base})")
        return

    elapsed_ms = (time.perf_counter() - started) * 1000
    logger.info(f"{_TAG} Steam API 连通性检测通过，延迟 {elapsed_ms:.0f}ms")


async def _before_core_start() -> None:
    """WS 服务与定时任务启动前执行的全部前置初始化。"""
    await _migrate_legacy_binds()


async def _after_core_start() -> None:
    """服务启动后执行的全部自检项。"""
    await _api_key_startup_check()
    await _api_connectivity_startup_check()


def register_launch_hooks() -> None:
    """向核心统一登记插件启动前后钩子，重复调用幂等。"""
    global _registered
    if _registered:
        return
    _registered = True
    on_core_start_before(_before_core_start)
    on_core_start(_after_core_start)
