"""IWishlistService 愿望单读写模型。"""

from pydantic import Field

from .base import SteamModel


class WishlistItem(SteamModel):
    appid: int = 0
    priority: int = 0
    date_added: int = 0


class WishlistPayload(SteamModel):
    items: list[WishlistItem] = Field(default_factory=list)


class WishlistResponse(SteamModel):
    response: WishlistPayload = Field(default_factory=WishlistPayload)


class WishlistMutationResponse(SteamModel):
    response: dict[str, bool] = Field(default_factory=dict)
