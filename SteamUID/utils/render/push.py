"""状态变化推送编排：把筛选后的事件渲染成文字或图片并逐会话发出。

放在渲染层是因为组装消息要用到卡片渲染与静态资源直链，按依赖方向 helper 不能反向引用。
"""

import asyncio
from dataclasses import replace
from collections.abc import Sequence

from gsuid_core.logger import logger
from gsuid_core.models import Message
from gsuid_core.segment import MessageSegment

from ..downloader import download
from ..helper.config import hide_id
from ..helper.notify import Delivery, cd_mark, build_message, collect_deliveries
from ..helper.status import (
    CARD_KINDS,
    GAME_KINDS,
    ACHIEVEMENT_KIND,
    PushOptions,
    UserStatusEvent,
    is_image_mode,
    is_merge_mode,
)
from ..helper.profile import load_frame_name
from .html.game_status import (
    CardItem,
    AchievementRow,
    GameStatusItem,
    AchievementItem,
    render_game_status,
)
from ..helper.game_cover import CoverResolution, resolve_cover
from .html.static_assets import get_img_cache_url, get_default_avatar_url
from ..helper.game_detail import preferred_game_names

_TAG = "[Steam·状态推送]"
_PREFIX = "[Steam]"

_Entry = tuple[UserStatusEvent, str]
_AchievementKey = tuple[str, str]
# 一张卡与它涉及的事件；发图成功后就这些事件更新冷却
_CardGroup = tuple[CardItem, tuple[_Entry, ...]]


async def dispatch_events(events: Sequence[UserStatusEvent], *, options: PushOptions) -> None:
    """推送入口：筛选并聚合后，按推送方式组装文字或图片发送。"""
    deliveries = await collect_deliveries(events, options)
    if not deliveries:
        return
    deliveries = await _localize_deliveries(deliveries, options)
    if is_image_mode(options.mode):
        await _dispatch_image(deliveries, options)
    else:
        await _dispatch_text(deliveries, options)


async def _localize_deliveries(deliveries: Sequence[Delivery], options: PushOptions) -> list[Delivery]:
    """只对确定要发送的游戏事件请求译名；同一 appid 在一次推送中只查一次。"""
    if not options.force_steamcmd_name:
        return list(deliveries)
    game_entries = [
        (event, group_name)
        for delivery in deliveries
        for event, group_name in delivery.entries
        if event.appid and event.kind in GAME_KINDS | {ACHIEVEMENT_KIND}
    ]
    if not game_entries:
        return list(deliveries)
    appids = list(dict.fromkeys(event.appid for event, _ in game_entries))
    fallbacks: dict[str, str] = {}
    for event, _ in game_entries:
        if event.appid not in fallbacks:
            fallbacks[event.appid] = event.game_name or event.appid
    localized = await preferred_game_names(appids, fallbacks=fallbacks, lang=options.region_lang, force=True)
    localized_deliveries: list[Delivery] = []
    for delivery in deliveries:
        entries = tuple(
            (
                replace(event, game_name=localized[event.appid])
                if event.appid in localized and event.kind in GAME_KINDS | {ACHIEVEMENT_KIND}
                else event,
                group_name,
            )
            for event, group_name in delivery.entries
        )
        localized_deliveries.append(Delivery(sub=delivery.sub, entries=entries))
    return localized_deliveries


async def _dispatch_text(deliveries: Sequence[Delivery], options: PushOptions) -> None:
    merge = is_merge_mode(options.mode)
    for delivery in deliveries:
        if merge:
            text = _merge_text(delivery.entries)
            await _send(delivery, text, options, _events_of(delivery.entries))
            continue
        for entry in delivery.entries:
            await _send(delivery, _single_text(entry), options, [entry[0]])


async def _dispatch_image(deliveries: Sequence[Delivery], options: PushOptions) -> None:
    split = [(delivery, _partition(delivery.entries)) for delivery in deliveries]
    card_entries = [entry for _, (cards, _) in split for entry in cards]
    if card_entries:
        covers = await _resolve_covers(card_entries, options)
        avatars = await _resolve_avatars(card_entries)
        frames = await _resolve_frames(card_entries)
        icons = await _resolve_icons(card_entries)
    else:
        covers = {}
        avatars = {}
        frames = {}
        icons = {}

    merge = is_merge_mode(options.mode)
    for delivery, (cards, texts) in split:
        groups = _card_groups(cards, covers, avatars, frames, icons, options)
        if groups and merge:
            await _send_image(delivery, groups, options)
        else:
            for group in groups:
                await _send_image(delivery, [group], options)
        if not texts:
            continue
        if merge:
            await _send(delivery, _merge_text(texts), options, _events_of(texts))
            continue
        for entry in texts:
            await _send(delivery, _single_text(entry), options, [entry[0]])


def _partition(entries: Sequence[_Entry]) -> tuple[list[_Entry], list[_Entry]]:
    """拆出能出图的与只能发文字的事件；当前所有通知类型都有卡片。"""
    cards = [entry for entry in entries if entry[0].kind in CARD_KINDS]
    texts = [entry for entry in entries if entry[0].kind not in CARD_KINDS]
    return cards, texts


def _card_groups(
    cards: Sequence[_Entry],
    covers: dict[str, CoverResolution],
    avatars: dict[str, str],
    frames: dict[str, str],
    icons: dict[str, str],
    options: PushOptions,
) -> list[_CardGroup]:
    """状态事件一个事件一张卡，成就事件同一玩家同一游戏合成一张卡。"""
    achievement_entries: dict[_AchievementKey, list[_Entry]] = {}
    for entry in cards:
        event = entry[0]
        if event.kind != ACHIEVEMENT_KIND:
            continue
        key = (event.steamid64, event.appid)
        if key in achievement_entries:
            achievement_entries[key].append(entry)
        else:
            achievement_entries[key] = [entry]

    groups: list[_CardGroup] = []
    emitted: set[_AchievementKey] = set()
    for entry in cards:
        event = entry[0]
        if event.kind != ACHIEVEMENT_KIND:
            groups.append((_card_item(event, entry[1], covers, avatars, frames, options), (entry,)))
            continue
        key = (event.steamid64, event.appid)
        if key in emitted:
            continue
        emitted.add(key)
        merged = tuple(achievement_entries[key])
        groups.append((_achievement_item(merged, avatars, frames, icons), merged))
    return groups


async def _send_image(
    delivery: Delivery,
    groups: Sequence[_CardGroup],
    options: PushOptions,
) -> None:
    """出图并发送；渲染失败时降级为文字，避免整轮推送丢失。"""
    items = [item for item, _ in groups]
    entries = [entry for _, group in groups for entry in group]
    try:
        image = await render_game_status(items)
    except RuntimeError as error:
        logger.warning(f"{_TAG} 出图失败，降级为文字: {error!r}")
        text = _merge_text(entries) if is_merge_mode(options.mode) else _single_text(entries[0])
        await _send(delivery, text, options, _events_of(entries))
        return
    await _send(delivery, MessageSegment.image(image), options, _events_of(entries))


async def _send(
    delivery: Delivery,
    payload: str | Message,
    options: PushOptions,
    marked: Sequence[UserStatusEvent],
) -> None:
    """发一条消息；成功后对该消息涉及的事件更新推送冷却。"""
    try:
        await delivery.sub.send(payload)
    except Exception as error:
        logger.warning(f"{_TAG} 推送失败 steamid={marked[0].steamid64}: {type(error).__name__}")
        return
    for event in marked:
        cd_mark(event.steamid64, delivery.sub.group_id, options.cd_seconds)


def _single_text(entry: _Entry) -> str:
    return f"{_PREFIX} {build_message(entry[0], entry[1])}"


def _merge_text(entries: Sequence[_Entry]) -> str:
    body = "\n".join(build_message(event, name) for event, name in entries)
    return f"{_PREFIX}\n{body}"


def _events_of(entries: Sequence[_Entry]) -> list[UserStatusEvent]:
    return [event for event, _ in entries]


def _card_item(
    event: UserStatusEvent,
    name: str,
    covers: dict[str, CoverResolution],
    avatars: dict[str, str],
    frames: dict[str, str],
    options: PushOptions,
) -> GameStatusItem:
    avatar_url = get_default_avatar_url()
    if event.avatar in avatars:
        avatar_url = avatars[event.avatar]
    game_name = event.game_name
    cover_url = ""
    if options.with_cover and event.appid in covers:
        resolved = covers[event.appid]
        if resolved.game_name:
            game_name = resolved.game_name
        cover_url = get_img_cache_url(resolved.image_name)
    frame_url = frames[event.steamid64] if event.steamid64 in frames else ""
    return GameStatusItem(
        kind=event.kind,
        nickname=hide_id(event.nickname or event.steamid64),
        group_name=name,
        game_name=game_name or event.appid,
        avatar_url=avatar_url,
        frame_url=frame_url,
        cover_url=cover_url,
    )


def _achievement_item(
    entries: Sequence[_Entry],
    avatars: dict[str, str],
    frames: dict[str, str],
    icons: dict[str, str],
) -> AchievementItem:
    """把同一玩家同一游戏的成就事件拼成一张卡，成就按事件顺序往下排。"""
    event = entries[0][0]
    avatar_url = get_default_avatar_url()
    if event.avatar in avatars:
        avatar_url = avatars[event.avatar]
    frame_url = frames[event.steamid64] if event.steamid64 in frames else ""
    rows: list[AchievementRow] = []
    for unlock_event, _ in entries:
        unlock = unlock_event.achievement
        icon_url = icons[unlock.icon] if unlock.icon in icons else ""
        unlocked_at = unlock.time if unlock.time > 0 else unlock_event.ts
        rows.append(
            AchievementRow(
                name=unlock.name,
                description=unlock.description,
                icon_url=icon_url,
                unlocked_at=unlocked_at,
                global_percent=unlock.global_percent,
            )
        )
    return AchievementItem(
        nickname=hide_id(event.nickname or event.steamid64),
        group_name=entries[0][1],
        game_name=event.game_name or event.appid,
        avatar_url=avatar_url,
        frame_url=frame_url,
        achievements=tuple(rows),
    )


async def _resolve_covers(entries: Sequence[_Entry], options: PushOptions) -> dict[str, CoverResolution]:
    """开关开启时，按 appid 去重解析封面与译名；关闭时不做任何请求。"""
    if not options.with_cover:
        return {}
    wanted: set[str] = set()
    for event, _ in entries:
        if event.kind in GAME_KINDS and event.appid:
            wanted.add(event.appid)
    ordered = sorted(wanted)
    results = await asyncio.gather(
        *(
            resolve_cover(
                appid,
                country=options.region_cc,
                lang=options.region_lang,
                griddb_key=options.griddb_key,
                force_steamcmd=options.force_steamcmd_name,
            )
            for appid in ordered
        ),
        return_exceptions=True,
    )
    covers: dict[str, CoverResolution] = {}
    for key, result in zip(ordered, results):
        if isinstance(result, BaseException):
            logger.warning(f"{_TAG} 封面解析失败 appid={key}: {type(result).__name__}")
            continue
        if result.image_name or result.game_name:
            covers[key] = result
    return covers


async def _resolve_avatars(entries: Sequence[_Entry]) -> dict[str, str]:
    urls = [event.avatar for event, _ in entries if event.avatar]
    return await _resolve_images(urls)


async def _resolve_frames(entries: Sequence[_Entry]) -> dict[str, str]:
    """按 steamid 去重取静态头像框直链；走装扮缓存，单点失败不进表。"""
    steamids = sorted({event.steamid64 for event, _ in entries if event.steamid64})
    if not steamids:
        return {}
    results = await asyncio.gather(*(load_frame_name(steamid) for steamid in steamids), return_exceptions=True)
    links: dict[str, str] = {}
    for steamid, result in zip(steamids, results):
        if isinstance(result, BaseException):
            logger.warning(f"{_TAG} 头像框解析失败 steamid={steamid}: {type(result).__name__}")
            continue
        if result:
            links[steamid] = get_img_cache_url(result)
    return links


async def _resolve_icons(entries: Sequence[_Entry]) -> dict[str, str]:
    urls = [event.achievement.icon for event, _ in entries if event.kind == ACHIEVEMENT_KIND and event.achievement.icon]
    return await _resolve_images(urls)


async def _resolve_images(urls: Sequence[str]) -> dict[str, str]:
    """把外链图片落 img_cache 并换成挂载直链；失败项不进表，由调用方兜底。"""
    ordered = sorted(set(urls))
    if not ordered:
        return {}
    results = await asyncio.gather(*(download(url, kind="image") for url in ordered), return_exceptions=True)
    links: dict[str, str] = {}
    for url, result in zip(ordered, results):
        if isinstance(result, BaseException) or result is None:
            continue
        link = get_img_cache_url(result.name)
        if link:
            links[url] = link
    return links
