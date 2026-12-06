"""Steam 时长 PK 数据聚合：多目标解析、并发拉库、几何平均共有排行与出图。"""

import math
import asyncio
from dataclasses import dataclass
from collections.abc import Sequence

from gsuid_core.models import Event

from ..steam_config import SteamConfig
from ..utils.api.models import OwnedGamesPayload
from ..utils.helper.bind import get_main_steamid64
from ..utils.helper.config import region_cc, region_lang, griddb_cover_key
from ..utils.helper.command import resolve_steamid64
from ..utils.helper.library import MIN_PLAYTIME_MINUTES
from ..utils.helper.profile import (
    SteamProfile,
    load_profile_assets,
    load_initiator_card_background_name,
)
from ..utils.helper.steam_api import fetch_owned_games
from ..utils.helper.game_cover import resolve_cover_names
from ..utils.helper.game_detail import resolve_game_names, preferred_game_names
from ..utils.render.html.pk_card import (
    PkCard,
    PkPlayer,
    PkCommonRow,
    PkLongestItem,
    render_pk_card,
)
from ..utils.render.html.account_pill import PillAccount
from ..utils.render.html.static_assets import (
    get_img_cache_url,
    resolve_card_bg_url,
    get_default_avatar_url,
)

MAX_PK_PLAYERS = 5
_COMMON_LIMIT = 15
_LONGEST_LIMIT = 5
_CARD_TITLE = "steam 游戏时长 PK"


@dataclass(frozen=True)
class _PlayerLibrary:
    """单名玩家的游戏库聚合；资料未公开或无游戏时 is_public 为假。"""

    is_public: bool
    total_minutes: int
    played_count: int
    playtimes: dict[str, int]
    api_names: dict[str, str]


def _extract_at_user_ids(raw_at_list: Sequence[object]) -> list[str]:
    """把事件里的 at_list 收窄为非空字符串列表。"""
    uids: list[str] = []
    for item in raw_at_list:
        if not isinstance(item, (str, int)):
            continue
        uid = str(item).strip()
        if uid:
            uids.append(uid)
    return uids


async def _resolve_pk_steamids(ev: Event) -> list[str]:
    """解析 PK 参赛 SteamID64：1 个目标时补充发起人，2～5 个时不包含发起人。"""
    at_uids = _extract_at_user_ids(ev.at_list)
    if at_uids and not SteamConfig.get_config("AllowAt").data:
        raise ValueError("管理员未开放 @ 他人功能")

    raw_targets: list[str] = []
    for uid in at_uids:
        sid = await get_main_steamid64(ev, uid)
        if sid is None:
            raise ValueError("被 @ 的用户尚未绑定 steam 账号")
        raw_targets.append(sid)

    for token in ev.text.split():
        sid = await resolve_steamid64(token)
        if sid is None:
            raise ValueError(f"无法识别的账号参数：{token}")
        raw_targets.append(sid)

    if not raw_targets:
        raise ValueError("请指定 PK 对象，例如：steampk @好友 或 steampk 好友码1 好友码2")

    if len(raw_targets) == 1:
        self_sid = await get_main_steamid64(ev, ev.user_id)
        if self_sid is None:
            raise ValueError("请先绑定 steam 账号")
        if self_sid == raw_targets[0]:
            raise ValueError("不能与自己进行 PK")
        return [self_sid, raw_targets[0]]

    targets = list(dict.fromkeys(raw_targets))
    if len(targets) < 2:
        raise ValueError("至少需要两位不同的 Steam 玩家才能 PK")
    if len(targets) > MAX_PK_PLAYERS:
        raise ValueError(f"最多支持 {MAX_PK_PLAYERS} 位玩家同时 PK")
    return targets


def _parse_library(payload: OwnedGamesPayload) -> _PlayerLibrary:
    """将 GetOwnedGames 响应转为只含结构化字段的库存汇总。"""
    if "games" not in payload or not payload["games"]:
        return _PlayerLibrary(
            is_public=False,
            total_minutes=0,
            played_count=0,
            playtimes={},
            api_names={},
        )

    playtimes: dict[str, int] = {}
    api_names: dict[str, str] = {}
    for game in payload["games"]:
        if "appid" not in game:
            continue
        appid = str(game["appid"])
        minutes = game["playtime_forever"] if "playtime_forever" in game else 0
        playtimes[appid] = minutes
        if "name" in game and game["name"]:
            api_names[appid] = game["name"]

    if not playtimes:
        return _PlayerLibrary(
            is_public=False,
            total_minutes=0,
            played_count=0,
            playtimes={},
            api_names={},
        )

    total_minutes = sum(playtimes.values())
    played_count = sum(1 for minutes in playtimes.values() if minutes > 0)
    return _PlayerLibrary(
        is_public=True,
        total_minutes=total_minutes,
        played_count=played_count,
        playtimes=playtimes,
        api_names=api_names,
    )


def _account_pill(profile: SteamProfile) -> PillAccount:
    """Steam 资料转胶囊数据，图片统一走 img_cache 挂载直链。"""
    return PillAccount(
        name=profile.name,
        friend_code=profile.friend_code,
        avatar_url=get_img_cache_url(profile.avatar_name) or get_default_avatar_url(),
        frame_url=get_img_cache_url(profile.frame_name),
        background_url=get_img_cache_url(profile.background_name),
    )


def _common_appids(libraries: Sequence[_PlayerLibrary], public_indices: Sequence[int]) -> list[str]:
    """筛选公开玩家均有 ≥10 分钟游玩的共有游戏，按几何平均数降序截取。"""
    first_lib = libraries[public_indices[0]]
    shared = {appid for appid, minutes in first_lib.playtimes.items() if minutes >= MIN_PLAYTIME_MINUTES}
    for idx in public_indices[1:]:
        lib = libraries[idx]
        shared = {appid for appid in shared if appid in lib.playtimes and lib.playtimes[appid] >= MIN_PLAYTIME_MINUTES}
    if not shared:
        return []

    def score(appid: str) -> tuple[float, int, int]:
        values = [libraries[idx].playtimes[appid] for idx in public_indices]
        log_mean = sum(math.log(v) for v in values) / len(values)
        return (log_mean, sum(values), -int(appid))

    ranked = sorted(shared, key=score, reverse=True)
    return ranked


def _longest_appids(library: _PlayerLibrary) -> list[tuple[str, int]]:
    """单个公开玩家游玩时长最长的 Top N。"""
    if not library.is_public:
        return []
    played = [(appid, minutes) for appid, minutes in library.playtimes.items() if minutes > 0]
    played.sort(key=lambda item: (item[1], -int(item[0])), reverse=True)
    return played[:_LONGEST_LIMIT]


async def _resolve_missing_names(
    appids: Sequence[str],
    api_names: dict[str, str],
    *,
    cc: str,
    lang: str,
) -> dict[str, str]:
    """仅对接口未带游戏名的 appid 补查商店名称。"""
    missing = [appid for appid in appids if appid not in api_names or not api_names[appid]]
    if not missing:
        return {}
    return await resolve_game_names(missing, cc=cc, lang=lang)


async def build_steam_pk(ev: Event) -> bytes:
    """steampk 业务入口：拉取多人资料与游戏库，汇总并渲染出图。"""
    keys = SteamConfig.get_config("SteamAPIKey").data
    if not keys:
        raise ValueError("请先配置 Steam API Key")

    targets = await _resolve_pk_steamids(ev)
    cooldown = SteamConfig.get_config("KeyPoolCooldown").data

    profiles, raw_libraries, card_bg_name = await asyncio.gather(
        asyncio.gather(*(load_profile_assets(sid) for sid in targets)),
        asyncio.gather(*(fetch_owned_games(sid, keys=keys, cooldown=cooldown) for sid in targets)),
        load_initiator_card_background_name(ev),
    )

    libraries = [_parse_library(payload) for payload in raw_libraries]
    public_indices = [idx for idx, lib in enumerate(libraries) if lib.is_public]
    if len(public_indices) < 2:
        private_names = [profiles[idx].name for idx, lib in enumerate(libraries) if not lib.is_public]
        if not public_indices:
            raise ValueError("目标玩家的游戏库均未公开或暂无游戏数据，无法进行 PK")
        raise ValueError(f"{'、'.join(private_names)} 的游戏库未公开或暂无游戏，有效对比人数不足 2 人，无法进行 PK")

    public_totals = [libraries[idx].total_minutes for idx in public_indices]
    max_total = max(public_totals)
    has_unique_total_winner = max_total > 0 and public_totals.count(max_total) == 1

    all_common_ranked = _common_appids(libraries, public_indices)
    common_total_count = len(all_common_ranked)
    top_common_appids = all_common_ranked[:_COMMON_LIMIT]
    longest_by_player_raw = [_longest_appids(lib) for lib in libraries]

    merged_api_names: dict[str, str] = {}
    for idx in public_indices:
        merged_api_names.update(libraries[idx].api_names)

    display_appids = list(
        dict.fromkeys(
            [
                *top_common_appids,
                *(appid for items in longest_by_player_raw for appid, _ in items),
            ]
        )
    )

    country = region_cc()
    lang = region_lang()
    if display_appids:
        covers, fetched_names = await asyncio.gather(
            resolve_cover_names(
                display_appids,
                country=country,
                lang=lang,
                griddb_key=griddb_cover_key(),
            ),
            _resolve_missing_names(display_appids, merged_api_names, cc=country, lang=lang),
        )
        fallbacks: dict[str, str] = {}
        for appid in display_appids:
            if appid in fetched_names and fetched_names[appid]:
                fallbacks[appid] = fetched_names[appid]
            elif appid in merged_api_names and merged_api_names[appid]:
                fallbacks[appid] = merged_api_names[appid]
            else:
                fallbacks[appid] = appid
        names = await preferred_game_names(display_appids, fallbacks=fallbacks, lang=lang)
    else:
        covers = {}
        names = {}

    pk_players = tuple(
        PkPlayer(
            account=_account_pill(profile),
            is_public=lib.is_public,
            total_minutes=lib.total_minutes,
            played_count=lib.played_count,
            is_total_winner=(lib.is_public and has_unique_total_winner and lib.total_minutes == max_total),
        )
        for profile, lib in zip(profiles, libraries)
    )

    common_rows = tuple(
        PkCommonRow(
            appid=appid,
            name=names[appid] if appid in names else appid,
            cover_url=get_img_cache_url(covers[appid]) if appid in covers else "",
            minutes_by_player=tuple(lib.playtimes[appid] if lib.is_public else None for lib in libraries),
        )
        for appid in top_common_appids
    )

    longest_by_player = tuple(
        tuple(
            PkLongestItem(
                appid=appid,
                name=names[appid] if appid in names else appid,
                cover_url=get_img_cache_url(covers[appid]) if appid in covers else "",
                playtime_minutes=minutes,
            )
            for appid, minutes in items
        )
        for items in longest_by_player_raw
    )

    card = PkCard(
        title=_CARD_TITLE,
        players=pk_players,
        common_total_count=common_total_count,
        common_rows=common_rows,
        longest_by_player=longest_by_player,
        longest_limit=_LONGEST_LIMIT,
        card_bg_url=resolve_card_bg_url(card_bg_name),
    )
    return await render_pk_card(card)
