"""Steam 扫码登录与网页端令牌相关模型。"""

from typing import Literal

from pydantic import Field

from .base import SteamModel


class BeginQrPayload(SteamModel):
    client_id: str = ""
    challenge_url: str = ""
    request_id: str = ""
    interval: float = 0.0
    version: int = 0


class BeginQrResponse(SteamModel):
    response: BeginQrPayload = Field(default_factory=BeginQrPayload)


class QrPollPayload(SteamModel):
    refresh_token: str = ""
    access_token: str = ""
    account_name: str = ""
    had_remote_interaction: bool = False
    new_challenge_url: str = ""


class QrPollResponse(SteamModel):
    response: QrPollPayload = Field(default_factory=QrPollPayload)


class QrChallenge(SteamModel):
    """一次扫码会话：二维码内容与轮询所需参数。"""

    client_id: str
    request_id: str
    challenge_url: str
    interval: float


class QrWaiting(SteamModel):
    """等待手机端确认：done 恒为 False，scanned 表示已扫码。"""

    done: Literal[False] = False
    scanned: bool


class QrReady(SteamModel):
    """已确认，拿到凭据。"""

    done: Literal[True] = True
    steamid64: str
    account_name: str
    access_token: str
    refresh_token: str


QrPollResult = QrWaiting | QrReady


class AccessTokenPayload(SteamModel):
    access_token: str = ""
    refresh_token: str = ""


class FinalizeTransferEntry(SteamModel):
    url: str = ""
    params: dict[str, str] = Field(default_factory=dict)


class FinalizeLoginResponse(SteamModel):
    steamID: str = ""
    redir: str = ""
    transfer_info: list[FinalizeTransferEntry] = Field(default_factory=list)


class AjaxRefreshResponse(SteamModel):
    success: bool = False
    login_url: str = ""
    steamID: str = ""
    nonce: str = ""
    auth: str = ""
    redir: str = ""
    error: int = 0


class SetTokenResponse(SteamModel):
    result: int = 0
    rtExpiry: int = 0
