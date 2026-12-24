"""IFamilyGroupsService 家庭组与家庭共享库模型。"""

from pydantic import Field

from .base import SteamModel


class FamilyGroupForUserPayload(SteamModel):
    family_groupid: str = ""
    is_not_member_of_any_group: bool = False


class FamilyGroupForUserResponse(SteamModel):
    response: FamilyGroupForUserPayload = Field(default_factory=FamilyGroupForUserPayload)


class SharedLibraryApp(SteamModel):
    appid: int = 0
    owner_steamids: list[str] = Field(default_factory=list)
    name: str = ""
    capsule_filename: str = ""
    img_icon_hash: str = ""
    exclude_reason: int = 0
    rt_time_acquired: int = 0
    rt_last_played: int = 0
    rt_playtime: int = 0
    app_type: int = 0


class SharedLibraryAppsPayload(SteamModel):
    apps: list[SharedLibraryApp] = Field(default_factory=list)
    owner_steamid: str = ""


class SharedLibraryAppsResponse(SteamModel):
    response: SharedLibraryAppsPayload = Field(default_factory=SharedLibraryAppsPayload)
