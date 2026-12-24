"""Steam 排行榜接口请求与响应模型。"""

from pydantic import Field

from .base import SteamModel
from .store import StoreBrowseItem, StoreBrowseContext, StoreItemDataRequest


class WeeklyTopSellersQuery(SteamModel):
    country_code: str
    context: StoreBrowseContext
    data_request: StoreItemDataRequest
    start_date: int | None = None
    page_start: int = 0
    page_count: int = 30


class ChartsQuery(SteamModel):
    """当前在线榜与本周活跃榜的请求体一致，共用一个结构。"""

    context: StoreBrowseContext
    data_request: StoreItemDataRequest


class WeeklyTopSellerRank(SteamModel):
    rank: int = 0
    appid: int = 0
    item: StoreBrowseItem | None = None


class WeeklyTopSellersPayload(SteamModel):
    start_date: int = 0
    ranks: list[WeeklyTopSellerRank] = Field(default_factory=list)


class WeeklyTopSellersResponse(SteamModel):
    response: WeeklyTopSellersPayload = Field(default_factory=WeeklyTopSellersPayload)


class ConcurrentPlayersRank(SteamModel):
    rank: int = 0
    appid: int = 0
    concurrent_in_game: int = 0
    peak_in_game: int = 0
    item: StoreBrowseItem | None = None


class ConcurrentPlayersPayload(SteamModel):
    last_update: int = 0
    ranks: list[ConcurrentPlayersRank] = Field(default_factory=list)


class ConcurrentPlayersResponse(SteamModel):
    response: ConcurrentPlayersPayload = Field(default_factory=ConcurrentPlayersPayload)


class MostPlayedRank(SteamModel):
    rank: int = 0
    appid: int = 0
    last_week_rank: int = 0
    peak_in_game: int = 0
    item: StoreBrowseItem | None = None


class MostPlayedPayload(SteamModel):
    rollup_date: int = 0
    ranks: list[MostPlayedRank] = Field(default_factory=list)


class MostPlayedResponse(SteamModel):
    response: MostPlayedPayload = Field(default_factory=MostPlayedPayload)
