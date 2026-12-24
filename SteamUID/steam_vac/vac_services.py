"""steamvac：取封禁汇总与昵称，拼成给用户的文本。"""

import asyncio
import datetime
from collections.abc import Sequence

from ..steam_config import SteamConfig
from ..utils.helper.steamid import steamid64_to_friend_code
from ..utils.helper.steam_api import fetch_player_bans, fetch_player_summaries
from ..utils.api.models.player import PlayerSummary

# 官方只给了 none / probation 两个示例，其余取值原样展示不做翻译
_ECONOMY_TEXT: dict[str, str] = {
    "probation": "限制",
    "banned": "封禁",
}


def _nickname(players: Sequence[PlayerSummary], steamid64: str) -> str:
    """昵称取人物摘要，取不到时回落好友码。"""
    if players and players[0].personaname:
        return players[0].personaname
    return steamid64_to_friend_code(steamid64)


def _economy_line(raw: str) -> str:
    """经济封禁行；无封禁记录时不出这一行。"""
    if not raw or raw == "none":
        return ""
    if raw in _ECONOMY_TEXT:
        return f"经济封禁：{_ECONOMY_TEXT[raw]}"
    return f"经济封禁：{raw}"


def _last_ban_line(days: int, total_bans: int) -> str:
    """最后封禁时间行；无封禁记录时不出这一行。

    接口只回距最近一次封禁的天数，日期是按今天倒推出来的。
    """
    if total_bans <= 0:
        return ""
    date = datetime.date.today() - datetime.timedelta(days=days)
    return f"最后封禁时间：{date.isoformat()} (距今 {days} 天)"


async def build_ban_text(steamid64: str) -> str:
    """查询入口：封禁汇总与昵称并发取回，再拼文本。"""
    keys = SteamConfig.get_config("SteamAPIKey").data
    if not keys:
        raise ValueError("请先配置 Steam API Key")
    cooldown = SteamConfig.get_config("KeyPoolCooldown").data

    bans, players = await asyncio.gather(
        fetch_player_bans(steamid64, keys=keys, cooldown=cooldown),
        fetch_player_summaries([steamid64], keys=keys, cooldown=cooldown),
    )
    if not bans:
        raise ValueError("未找到该 Steam 用户")

    ban = bans[0]
    lines = [
        f"[Steam] 玩家 {_nickname(players, steamid64)} 封禁情况：",
        f"社区封禁状态：{'是' if ban.CommunityBanned else '否'}",
        _economy_line(ban.EconomyBan),
        f"VAC 封禁状态：{'是' if ban.VACBanned else '否'}",
        f"VAC 封禁次数：{ban.NumberOfVACBans} 次",
        f"被封禁游戏数量：{ban.NumberOfGameBans} 个",
        _last_ban_line(ban.DaysSinceLastBan, ban.NumberOfVACBans + ban.NumberOfGameBans),
    ]
    return "\n".join(line for line in lines if line)
