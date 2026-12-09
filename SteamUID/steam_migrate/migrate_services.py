"""steam迁移订阅状态：把 1.0 库内的推送开关与任务名迁移到框架订阅。"""

from collections.abc import Sequence

from gsuid_core.bot import Bot
from gsuid_core.logger import logger
from gsuid_core.models import Event
from gsuid_core.utils.database.models import Subscribe

from ..utils.helper.bind import is_subscribed, add_scope_subscribe
from ..utils.helper.notify import subscribe_task_name
from ..utils.helper.status import NOTIFY_KINDS
from ..utils.helper.announce import SUBSCRIBE_TASK as ANNOUNCE_TASK
from ..utils.helper.price_drop import SUBSCRIBE_TASK as PRICE_TASK
from ..utils.database.model_bind import LegacyPushRow, SteamUserBind

_TAG = "[Steam·订阅迁移]"
_BIND_TAG = "[Steam·数据迁移]"

# 遗留列 -> 2.0 通知类型；值必须取自 NOTIFY_KINDS
_LEGACY_KIND_BY_COLUMN: dict[str, str] = {
    "push_start_game": "开始游戏",
    "push_end_game": "结束游戏",
    "push_archivement": "获得成就",
}

# 1.0 的降价 / 公告订阅任务名，迁移时整表改写成 2.0 任务名
_LEGACY_PRICE_TASK = "steam商店降价订阅"
_LEGACY_ANNOUNCE_TASK = "订阅steam游戏公告"

# 群维度订阅的任务名：状态推送五类 + 公告 + 降价；探索队列按人订阅，不参与去重
_SCOPE_TASKS: tuple[str, ...] = (
    *(subscribe_task_name(kind) for kind in NOTIFY_KINDS),
    ANNOUNCE_TASK,
    PRICE_TASK,
)


def _subscribe_rows(rows: object) -> list[Subscribe]:
    """框架订阅查询无类型标注，这里立刻收窄为 Subscribe。"""
    if not isinstance(rows, Sequence):
        return []
    return [row for row in rows if isinstance(row, Subscribe)]


def _switch_flags(row: LegacyPushRow) -> dict[str, bool]:
    return {
        "push_start_game": row.push_start_game,
        "push_end_game": row.push_end_game,
        "push_archivement": row.push_archivement,
    }


async def _migrate_push_switches(rows: Sequence[LegacyPushRow]) -> int:
    """按遗留开关补订阅，已存在的不重复建立；返回新建条数。"""
    created = 0
    for row in rows:
        flags = _switch_flags(row)
        ev = Event(
            bot_id=row.bot_id,
            bot_self_id=row.bot_self_id,
            user_type=row.user_type,
            group_id=row.group_id,
            user_id=row.user_id,
            WS_BOT_ID=row.WS_BOT_ID,
        )
        for column, kind in _LEGACY_KIND_BY_COLUMN.items():
            if not flags[column]:
                continue
            if await is_subscribed(ev, row.steamid64, kind):
                continue
            await add_scope_subscribe(ev, subscribe_task_name(kind), row.steamid64)
            created += 1
    return created


async def _dedup_group_rows(task_name: str) -> int:
    """同一会话同一 uid 只留最新一行，清掉重连或旧版本留下的重复群订阅。"""
    rows = _subscribe_rows(await Subscribe.select_rows(task_name=task_name))
    kept: dict[tuple[str, str, str], Subscribe] = {}
    for row in rows:
        group_id = row.group_id
        uid = row.uid
        if not group_id or not uid:
            continue
        key = (row.bot_id, group_id, uid)
        if key not in kept or row.id > kept[key].id:
            kept[key] = row

    removed = 0
    for row in rows:
        group_id = row.group_id
        uid = row.uid
        if not group_id or not uid:
            continue
        if kept[(row.bot_id, group_id, uid)].id == row.id:
            continue
        removed += await Subscribe.delete_row(id=row.id)
    return removed


async def _rename_task(old_name: str, new_name: str) -> int:
    """旧任务名的订阅整表改写成新任务名；返回影响行数。"""
    rows = _subscribe_rows(await Subscribe.select_rows(task_name=old_name))
    if not rows:
        return 0
    await Subscribe.update_data_by_data({"task_name": old_name}, {"task_name": new_name})
    return len(rows)


async def migrate_subscribe_state(bot: Bot) -> None:
    """全量迁移：补推送订阅、改写降价 / 公告任务名，并清掉重复的群订阅行。"""
    scan = await SteamUserBind.scan_legacy_push_rows()
    if scan is None:
        raise ValueError("读取旧版订阅数据失败，请稍后重试")

    price_renamed = await _rename_task(_LEGACY_PRICE_TASK, PRICE_TASK)
    announce_renamed = await _rename_task(_LEGACY_ANNOUNCE_TASK, ANNOUNCE_TASK)
    created = await _migrate_push_switches(scan.rows) if scan.has_legacy_columns else 0

    cleaned = 0
    for task_name in _SCOPE_TASKS:
        cleaned += await _dedup_group_rows(task_name)

    if not scan.has_legacy_columns and not price_renamed and not announce_renamed and not cleaned:
        await bot.send("无旧版本数据，无需迁移")
        return

    logger.info(
        f"{_TAG} 迁移完成: 新建推送订阅 {created} 条 / 跳过 {scan.skipped} 行, "
        f"改写降价 {price_renamed} 条, 改写公告 {announce_renamed} 条, 清理重复 {cleaned} 条"
    )

    lines = ["迁移完成："]
    if scan.has_legacy_columns:
        lines.append(f"新建推送订阅 {created} 条")
        if scan.skipped:
            lines.append(f"跳过异常数据 {scan.skipped} 行")
    lines.append(f"改写降价订阅 {price_renamed} 条")
    lines.append(f"改写公告订阅 {announce_renamed} 条")
    lines.append(f"清理重复群订阅 {cleaned} 条")
    await bot.send("\n".join(lines))


async def migrate_bind_data(bot: Bot) -> None:
    """强制忽略迁移完成标记，对旧 steambind 表执行一次增量补迁。"""
    result = await SteamUserBind.migrate_from_legacy(force=True)
    if not result.has_legacy_table:
        await bot.send("未检测到旧版绑定数据，无需迁移")
        return

    logger.info(
        f"{_BIND_TAG} 强制迁移完成: 新增迁入 {result.migrated} 条, "
        f"已存在跳过 {result.existing} 条, 同人合并 {result.merged} 条, 异人冲突覆盖 {result.conflicts} 条"
    )
    lines = [
        "绑定数据强制迁移完成：",
        f"新增迁入 {result.migrated} 条",
        f"已存在跳过 {result.existing} 条",
        f"同人多群合并 {result.merged} 条",
        f"异人冲突覆盖 {result.conflicts} 条",
    ]
    await bot.send("\n".join(lines))
