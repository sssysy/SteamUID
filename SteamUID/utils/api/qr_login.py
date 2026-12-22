"""Steam 扫码登录协议（IAuthenticationService Web QR 流程）。

只推进 BeginAuthSessionViaQR / PollAuthSessionStatus 两个接口与令牌获取，
凭据落库 / 会话校验由调用方处理。
"""

import base64
from types import TracebackType

from gsuid_core.logger import logger

from .auth import steamid_from_access_token
from .client import DEFAULT_USER_AGENT, make_async_client, request_ok_response
from .models import (
    QrReady,
    QrWaiting,
    QrChallenge,
    QrPollResult,
    QrPollResponse,
    BeginQrResponse,
)
from .endpoints import (
    AUTH_BEGIN_QR,
    API_BASE_DEFAULT,
    AUTH_POLL_STATUS,
    STORE_BASE_DEFAULT,
)

_TAG = "扫码登录"

# EAuthTokenPlatformType_WebBrowser = 2 + Store：对齐 Steam 2026 商店网页端
_PLATFORM_TYPE = 2
_WEBSITE_ID = "Store"


def _pb_varint(value: int) -> bytes:
    """编码 protobuf varint（无符号或 64 位补码）。"""
    masked = value & ((1 << 64) - 1)
    encoded = bytearray()
    while masked > 0x7F:
        encoded.append((masked & 0x7F) | 0x80)
        masked >>= 7
    encoded.append(masked)
    return bytes(encoded)


def _pb_string(field: int, text: str) -> bytes:
    raw = text.encode("utf-8")
    return _pb_varint((field << 3) | 2) + _pb_varint(len(raw)) + raw


def _pb_enum(field: int, value: int) -> bytes:
    return _pb_varint(field << 3) + _pb_varint(value)


def _encode_web_qr_request(device_name: str, website_id: str) -> str:
    """编码 CAuthentication_BeginAuthSessionViaQR_Request（嵌套 device_details）。"""
    details = _pb_string(1, device_name) + _pb_enum(2, _PLATFORM_TYPE)
    payload = _pb_varint((3 << 3) | 2) + _pb_varint(len(details)) + details + _pb_string(4, website_id)
    return base64.b64encode(payload).decode("ascii")


class SteamQrLogin:
    """对接官方 IAuthenticationService 的网页端扫码登录客户端。"""

    def __init__(
        self,
        *,
        api_base_url: str = API_BASE_DEFAULT,
        proxy: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        self.timeout = timeout
        self.api_base_url = api_base_url.rstrip("/")
        self.client_id = ""
        self.request_id = ""
        self.client = make_async_client(
            proxy=proxy,
            timeout=timeout,
            headers={
                "Origin": STORE_BASE_DEFAULT,
                "Referer": f"{STORE_BASE_DEFAULT}/",
                "Accept": "application/json",
            },
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def __aenter__(self) -> "SteamQrLogin":
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        await self.close()

    async def begin(self) -> QrChallenge:
        """发起扫码会话，返回二维码内容与轮询参数。"""
        encoded = _encode_web_qr_request(DEFAULT_USER_AGENT, _WEBSITE_ID)
        resp = await request_ok_response(
            self.client,
            "POST",
            f"{self.api_base_url}{AUTH_BEGIN_QR}",
            tag=_TAG,
            params={"format": "json"},
            data={"input_protobuf_encoded": encoded},
            timeout=self.timeout,
        )
        payload: BeginQrResponse = resp.json()
        response = payload["response"]
        if (
            "client_id" not in response
            or "challenge_url" not in response
            or "request_id" not in response
            or "interval" not in response
        ):
            raise ValueError("扫码登录会话创建失败，请稍后重试")

        self.client_id = str(response["client_id"])
        self.request_id = str(response["request_id"])
        return QrChallenge(
            client_id=self.client_id,
            request_id=self.request_id,
            challenge_url=response["challenge_url"],
            interval=float(response["interval"]),
        )

    async def poll(self) -> QrPollResult:
        """轮询一次授权状态：未确认返回等待态，已确认返回凭据。"""
        if not self.client_id or not self.request_id:
            raise ValueError("登录会话已失效，请重新发起登录")

        resp = await request_ok_response(
            self.client,
            "POST",
            f"{self.api_base_url}{AUTH_POLL_STATUS}",
            tag=_TAG,
            data={"client_id": self.client_id, "request_id": self.request_id},
            timeout=self.timeout,
        )
        payload: QrPollResponse = resp.json()
        response = payload["response"]

        if "new_challenge_url" in response:
            # 轮换出的新二维码扫不了，原 client_id 照样能收到确认，忽略新链接即可
            logger.debug(f"[Steam·{_TAG}] 服务端轮换了二维码，继续用原会话轮询")

        scanned = bool(response["had_remote_interaction"]) if "had_remote_interaction" in response else False
        if "refresh_token" not in response or "access_token" not in response:
            return QrWaiting(done=False, scanned=scanned)

        access_token = response["access_token"]
        return QrReady(
            done=True,
            steamid64=steamid_from_access_token(access_token),
            account_name=response["account_name"] if "account_name" in response else "",
            access_token=access_token,
            refresh_token=response["refresh_token"],
        )
