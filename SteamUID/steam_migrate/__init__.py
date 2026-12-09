"""Steam 数据迁移命令：1.0 订阅状态迁移与旧版绑定数据强制迁移。"""

from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.models import Event

from .migrate_services import migrate_bind_data, migrate_subscribe_state
from ..utils.helper.command import command_guard

migrate_sv = SV("Steam订阅迁移", pm=1)


@migrate_sv.on_fullmatch("迁移订阅状态", block=True)
@command_guard
async def steam_migrate_subscribe(bot: Bot, ev: Event) -> None:
    """steam迁移订阅状态：把 1.0 库内的订阅开关与任务名迁移到框架订阅。"""
    await migrate_subscribe_state(bot)


@migrate_sv.on_fullmatch("强制迁移绑定数据", block=True)
@command_guard
async def steam_force_migrate_bind(bot: Bot, ev: Event) -> None:
    """steam强制迁移绑定数据：忽略迁移完成标记，从旧绑定表增量补迁一次。"""
    await migrate_bind_data(bot)
