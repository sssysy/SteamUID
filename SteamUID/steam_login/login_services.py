"""扫码登录流程：风险确认、发起会话、发送二维码、轮询、落库与自动绑定。"""

import json
import time
import asyncio

from gsuid_core.bot import Bot
from gsuid_core.logger import logger
from gsuid_core.models import Event, Message
from gsuid_core.segment import MessageSegment

from ..steam_config import SteamConfig
from ..utils.api.auth import finalize_web_login, generate_session_id
from ..utils.api.models import QrReady
from ..utils.helper.bind import add_bind
from ..utils.api.qr_login import SteamQrLogin
from ..utils.helper.config import api_base, store_base
from ..utils.render.bind_card import render_bind_card_image
from ..utils.database.model_auth import SteamAuth
from ..utils.database.model_bind import SteamUserBind
from ..utils.render.pil.render_qr import render_qr_png

_TAG = "[Steam·扫码登录]"
_PREFIX = "[Steam]"
# 提示文案的有效期与轮询上限共用它，改动时文案自动同步
_QR_TTL_SECONDS = 120.0
_CONFIRM_TIMEOUT_SECONDS = 180.0
_CONFIRM_TEXT = "确认继续登录"
_RISK_NOTICE = (
    "【注意】Steam 登录会使账号在异地机器、异地IP上登录账号，而 Steam 对此情况极易产生异地红信。\n"
    "如果不需要使用帮助中的高级功能，使用【Steam绑定】命令即可使用大部分功能\n"
    "如果确认风险并希望继续登录，请在3分钟内发送【确认继续登录】，否则静默或发送任意文本取消登录"
)


def _at_user(ev: Event) -> Message:
    return MessageSegment.at(ev.user_id)


async def _notify(bot: Bot, ev: Event, text: str) -> None:
    """按 @用户 + [Steam] 的固定格式发一条普通消息。"""
    await bot.send([_at_user(ev), MessageSegment.text(f" {_PREFIX} {text}")])


async def _cancel_login(bot: Bot, ev: Event) -> None:
    """按确认阶段的固定文案告知登录已取消。"""
    await bot.send([_at_user(ev), MessageSegment.text(" 已取消 Steam 登录！")])


def _login_hint(user_id: str) -> str:
    minutes = int(_QR_TTL_SECONDS // 60)
    return (
        f'请使用 "Steam" App 扫描上方二维码进行登录。有效期 {minutes} 分钟\n'
        "注意：扫码登录后将获取到对应Steam账户的大部分权限，请谨慎操作！\n"
        f"校验码：{user_id}"
    )


async def _wait_for_confirm(
    bot: Bot,
    ev: Event,
    session: SteamQrLogin,
    interval: float,
) -> QrReady | None:
    """按服务端下发间隔轮询，直到确认或超时；扫码后先提示一次等待确认。"""
    deadline = time.monotonic() + _QR_TTL_SECONDS
    scanned_notified = False
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        await asyncio.sleep(min(interval, remaining))
        status = await session.poll()
        if status["done"]:
            return status
        if status["scanned"] and not scanned_notified:
            scanned_notified = True
            await _notify(bot, ev, "扫码成功，请在手机上点击确认登录按钮")


async def _complete_login(bot: Bot, ev: Event, ready: QrReady) -> None:
    """走 finalizelogin 签发商店会话后落库，未绑定时自动绑定，最后回发绑定卡片。"""
    steamid64 = ready["steamid64"]
    session_id = generate_session_id()
    finalized = await finalize_web_login(
        ready["refresh_token"],
        steamid64,
        session_id,
        store_base_url=store_base(),
    )
    if "access_token" not in finalized or not finalized["access_token"]:
        raise ValueError("Steam 网页会话签发失败，请重新登录")

    access_token = finalized["access_token"]
    refresh_token = (
        finalized["refresh_token"]
        if "refresh_token" in finalized and finalized["refresh_token"]
        else ready["refresh_token"]
    )
    cookies = {
        "sessionid": session_id,
        "steamLoginSecure": f"{steamid64}||{access_token}",
    }
    await SteamAuth.upsert_account(
        steamid64=steamid64,
        account_name=ready["account_name"],
        access_token=access_token,
        refresh_token=refresh_token,
        session_id=session_id,
        cookies_json=json.dumps(cookies),
        updated_at=int(time.time()),
    )

    existing = await SteamUserBind.get_bind_by_steamid(ev.bot_id, steamid64)
    if existing is None or existing.user_id != ev.user_id:
        replaced = await add_bind(
            ev,
            ev.user_id,
            steamid64,
            SteamConfig.get_config("DefaultNotifyTypes").data,
            replace_owner=True,
        )
        if replaced is not None:
            logger.info(f"{_TAG} 账号 {steamid64} 扫码登录覆盖旧归属 {replaced} -> {ev.user_id}")
    elif ev.group_id:
        await SteamUserBind.add_group(ev.user_id, ev.bot_id, ev.group_id)

    image = await render_bind_card_image(ev, ev.user_id)
    await bot.send(MessageSegment.image(image))
    logger.info(f"{_TAG} 账号 {steamid64} 扫码登录成功")


async def start_qr_login(bot: Bot, ev: Event) -> None:
    """扫码登录主流程：风险确认 → 二维码 → 轮询确认 → 落库绑定 → 回卡片。"""
    resp = await bot.receive_resp(_RISK_NOTICE, timeout=_CONFIRM_TIMEOUT_SECONDS)
    if resp is None or resp.text.strip() != _CONFIRM_TEXT:
        await _cancel_login(bot, ev)
        return

    async with SteamQrLogin(api_base_url=api_base()) as session:
        challenge = await session.begin()
        image = await render_qr_png(challenge["challenge_url"])
        await bot.send(MessageSegment.image(image))
        await bot.send(
            [
                _at_user(ev),
                MessageSegment.text(f"\n{_login_hint(ev.user_id)}"),
            ]
        )
        ready = await _wait_for_confirm(bot, ev, session, challenge["interval"])

    if ready is None:
        await _notify(bot, ev, "登录超时，请重新登录。")
        return
    await _complete_login(bot, ev, ready)
