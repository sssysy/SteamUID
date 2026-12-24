"""用户状态的领域模型、推送词表与纯比对逻辑。

只推导事件与编解码基线，不碰数据库、网络与配置，便于直接单测。
推送选项也放这里，供配置层组装后注入推送层，避免 utils 反向依赖配置。
"""

from typing import Literal
from dataclasses import field, dataclass

from ..api.models.base import SteamModel, dump_json_type, validate_json_type
from ..api.models.player import PlayerSummary, PlayerAchievement

# 成就事件：同一玩家同一游戏的成就往下拼成一张卡，其余事件一个一张卡
ACHIEVEMENT_KIND = "获得成就"

# 通知类型的唯一来源：配置项、订阅任务名与事件类型都取自这里
NOTIFY_KINDS: tuple[str, ...] = (
    "开始游戏",
    "结束游戏",
    ACHIEVEMENT_KIND,
    "用户上线",
    "用户离线",
)

StatusEventKind = Literal["开始游戏", "结束游戏", "获得成就", "用户上线", "用户离线"]

# 推送方式词表：分离/合并与文字/图片正交，靠下面两个集合判定
PUSH_MODES: tuple[str, ...] = ("纯文字分离", "纯文字合并", "图片分离", "图片合并")
DEFAULT_PUSH_MODE = "图片分离"
IMAGE_MODES: frozenset[str] = frozenset(("图片分离", "图片合并"))
MERGE_MODES: frozenset[str] = frozenset(("纯文字合并", "图片合并"))
# 需要游戏封面与游戏名的一类事件
GAME_KINDS: frozenset[str] = frozenset(("开始游戏", "结束游戏"))
# 出图的事件类型：每种通知都有对应卡片
CARD_KINDS: frozenset[str] = frozenset(NOTIFY_KINDS)


def is_image_mode(mode: str) -> bool:
    """推送方式是否出图。"""
    return mode in IMAGE_MODES


def is_merge_mode(mode: str) -> bool:
    """推送方式是否把一轮变化合并成一条消息。"""
    return mode in MERGE_MODES


@dataclass(frozen=True)
class PushOptions:
    """一次推送所需的全局选项，由调用方从配置读出后注入。"""

    kinds: frozenset[str]
    cd_seconds: int
    mode: str
    with_cover: bool
    force_steamcmd_name: bool
    region_cc: str
    region_lang: str
    griddb_key: str


@dataclass(frozen=True)
class AchievementUnlock:
    """新解锁的一条成就：名称、介绍、图标 URL 与解锁时间戳。"""

    name: str = ""
    description: str = ""
    icon: str = ""
    global_percent: str = ""
    time: int = 0


@dataclass(frozen=True)
class UserStatusEvent:
    """一次比对产出的待通知事件。"""

    kind: StatusEventKind
    steamid64: str
    ts: int
    nickname: str
    appid: str = ""
    game_name: str = ""
    achievement: AchievementUnlock = field(default_factory=AchievementUnlock)
    avatar: str = ""


class StatusSnapshot(SteamModel):
    """状态基线，只存比对与文案需要的字段。"""

    gameid: str = ""
    gameextrainfo: str = ""
    personastate: int | None = None
    personaname: str = ""
    avatarfull: str = ""


def to_snapshot(player: PlayerSummary) -> StatusSnapshot:
    """从玩家摘要提取基线字段；未下发 personastate 时记为 None。"""
    personastate = player.personastate if "personastate" in player.model_fields_set else None
    return StatusSnapshot(
        gameid=player.gameid,
        gameextrainfo=player.gameextrainfo,
        personastate=personastate,
        personaname=player.personaname,
        avatarfull=player.avatarfull,
    )


def snapshot_to_json(snapshot: StatusSnapshot) -> str:
    return snapshot.model_dump_json(exclude_none=True)


def snapshot_from_json(raw: str) -> StatusSnapshot:
    """解析基线 JSON；结构非法时抛 ValidationError。"""
    return StatusSnapshot.model_validate_json(raw)


def names_to_json(names: list[str]) -> str:
    return dump_json_type(list[str], names)


def names_from_json(raw: str) -> list[str]:
    """解析已解锁成就基线；结构非法时抛 ValidationError。"""
    return validate_json_type(list[str], raw)


def diff_status(
    steamid64: str,
    prev: StatusSnapshot | None,
    cur: StatusSnapshot,
    ts: int,
) -> list[UserStatusEvent]:
    """比对前后基线产出事件；无基线时只建基线、不产事件。

    仅当两侧都带 personastate 才判上下线，避免私密资料缺字段造成误报。
    """
    if prev is None:
        return []

    nickname = cur.personaname or prev.personaname
    avatar = cur.avatarfull
    events: list[UserStatusEvent] = []

    prev_game = prev.gameid
    cur_game = cur.gameid
    if prev_game != cur_game:
        if prev_game:
            events.append(
                UserStatusEvent(
                    kind="结束游戏",
                    steamid64=steamid64,
                    ts=ts,
                    nickname=nickname,
                    appid=prev_game,
                    game_name=prev.gameextrainfo,
                    avatar=avatar,
                )
            )
        if cur_game:
            events.append(
                UserStatusEvent(
                    kind="开始游戏",
                    steamid64=steamid64,
                    ts=ts,
                    nickname=nickname,
                    appid=cur_game,
                    game_name=cur.gameextrainfo,
                    avatar=avatar,
                )
            )

    if prev.personastate is not None and cur.personastate is not None:
        prev_online = prev.personastate != 0
        cur_online = cur.personastate != 0
        if prev_online != cur_online:
            events.append(
                UserStatusEvent(
                    kind="用户上线" if cur_online else "用户离线",
                    steamid64=steamid64,
                    ts=ts,
                    nickname=nickname,
                    avatar=avatar,
                )
            )
    return events


def unlocked_names(entries: list[PlayerAchievement]) -> list[str]:
    """已解锁成就的 apiname，保持接口返回顺序。"""
    names: list[str] = []
    for entry in entries:
        if not entry.apiname:
            continue
        if entry.achieved:
            names.append(entry.apiname)
    return names


def diff_achievements(prev: set[str], entries: list[PlayerAchievement]) -> list[str]:
    """相对基线新解锁的 apiname。"""
    fresh: list[str] = []
    for name in unlocked_names(entries):
        if name not in prev:
            fresh.append(name)
    return fresh
