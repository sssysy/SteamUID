"""Steam 时长 PK 命令：对比 2 至 5 位玩家的官方游戏时长。"""

from gsuid_core.sv import SV
from gsuid_core.bot import Bot
from gsuid_core.models import Event
from gsuid_core.segment import MessageSegment

from .pk_services import build_steam_pk
from ..utils.helper.command import command_guard

pk_sv = SV("steamPK相关")


@pk_sv.on_command("pk", block=True)
@command_guard
async def steam_pk(bot: Bot, ev: Event) -> None:
    """steampk<目标...>: 1 个目标时与发起人对比，2～5 个目标时直接多人对比。"""
    await bot.send(MessageSegment.image(await build_steam_pk(ev)))
