"""Steam 玩家、好友、游戏库、成就、社区资料与服务器状态模型。"""

from pydantic import Field, field_validator

from .base import SteamModel


class PlayerSummary(SteamModel):
    steamid: str = ""
    personaname: str = ""
    profileurl: str = ""
    avatar: str = ""
    avatarmedium: str = ""
    avatarfull: str = ""
    avatarhash: str = ""
    personastate: int = 0
    communityvisibilitystate: int = 0
    profilestate: int = 0
    timecreated: int = 0
    lastlogoff: int = 0
    realname: str = ""
    primaryclanid: str = ""
    loccountrycode: str = ""
    locstatecode: str = ""
    loccityid: int = 0
    gameid: str = ""
    gameextrainfo: str = ""
    gameserverip: str = ""


class PlayerSummariesPayload(SteamModel):
    players: list[PlayerSummary] = Field(default_factory=list)


class PlayerSummariesResponse(SteamModel):
    response: PlayerSummariesPayload = Field(default_factory=PlayerSummariesPayload)


class FriendEntry(SteamModel):
    steamid: str = ""
    relationship: str = ""
    friend_since: int = 0


class FriendListPayload(SteamModel):
    friends: list[FriendEntry] = Field(default_factory=list)


class FriendListResponse(SteamModel):
    friendslist: FriendListPayload | None = None


class PlayerBan(SteamModel):
    SteamId: str = ""
    CommunityBanned: bool = False
    VACBanned: bool = False
    NumberOfVACBans: int = 0
    DaysSinceLastBan: int = 0
    NumberOfGameBans: int = 0
    EconomyBan: str = ""


class PlayerBansPayload(SteamModel):
    players: list[PlayerBan] = Field(default_factory=list)


class ResolveVanityPayload(SteamModel):
    steamid: str = ""
    success: int = 0
    message: str = ""


class ResolveVanityResponse(SteamModel):
    response: ResolveVanityPayload = Field(default_factory=ResolveVanityPayload)


class OwnedGame(SteamModel):
    appid: int = 0
    name: str = ""
    playtime_forever: int = 0
    playtime_2weeks: int = 0
    playtime_windows_forever: int = 0
    playtime_mac_forever: int = 0
    playtime_linux_forever: int = 0
    playtime_deck_forever: int = 0
    rtime_last_played: int = 0
    img_icon_url: str = ""
    img_logo_url: str = ""
    has_community_visible_stats: bool = False
    content_descriptorids: list[int] = Field(default_factory=list)


class OwnedGamesPayload(SteamModel):
    game_count: int = 0
    games: list[OwnedGame] = Field(default_factory=list)


class OwnedGamesResponse(SteamModel):
    response: OwnedGamesPayload = Field(default_factory=OwnedGamesPayload)


class RecentlyPlayedGame(SteamModel):
    appid: int = 0
    name: str = ""
    playtime_2weeks: int = 0
    playtime_forever: int = 0
    img_icon_url: str = ""
    playtime_windows_forever: int = 0
    playtime_mac_forever: int = 0
    playtime_linux_forever: int = 0
    playtime_deck_forever: int = 0


class RecentlyPlayedGamesPayload(SteamModel):
    total_count: int = 0
    games: list[RecentlyPlayedGame] = Field(default_factory=list)


class RecentlyPlayedGamesResponse(SteamModel):
    response: RecentlyPlayedGamesPayload = Field(default_factory=RecentlyPlayedGamesPayload)


class PlayerAchievement(SteamModel):
    apiname: str = ""
    achieved: int = 0
    unlocktime: int = 0
    name: str = ""
    description: str = ""


class PlayerStatsPayload(SteamModel):
    steamID: str = ""
    gameName: str = ""
    achievements: list[PlayerAchievement] = Field(default_factory=list)
    success: bool | None = None
    error: str = ""


class PlayerAchievementsResponse(SteamModel):
    playerstats: PlayerStatsPayload = Field(default_factory=PlayerStatsPayload)


class AchievementSchemaEntry(SteamModel):
    name: str = ""
    defaultvalue: int = 0
    displayName: str = ""
    hidden: int = 0
    description: str = ""
    icon: str = ""
    icongray: str = ""


class GlobalAchievementPercentage(SteamModel):
    name: str = ""
    percent: str = ""

    @field_validator("percent", mode="before")
    @classmethod
    def _coerce_percent(cls, value: object) -> object:
        # Steam 全球成就百分比偶尔下发数字而非字符串，统一收成字符串供校验
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return str(value)
        return value


class AchievementPercentagesPayload(SteamModel):
    achievements: list[GlobalAchievementPercentage] = Field(default_factory=list)


class AchievementPercentagesResponse(SteamModel):
    achievementpercentages: AchievementPercentagesPayload = Field(default_factory=AchievementPercentagesPayload)


class AvailableGameStats(SteamModel):
    achievements: list[AchievementSchemaEntry] = Field(default_factory=list)


class SchemaGamePayload(SteamModel):
    gameName: str = ""
    gameVersion: str = ""
    availableGameStats: AvailableGameStats = Field(default_factory=AvailableGameStats)


class SchemaForGameResponse(SteamModel):
    game: SchemaGamePayload = Field(default_factory=SchemaGamePayload)


class CurrentPlayersPayload(SteamModel):
    player_count: int = 0
    result: int = 0


class CurrentPlayersResponse(SteamModel):
    response: CurrentPlayersPayload = Field(default_factory=CurrentPlayersPayload)


class ProfileItemEntry(SteamModel):
    communityitemid: str = ""
    item_type: int = 0
    item_title: str = ""
    item_description: str = ""
    image_small: str = ""
    image_large: str = ""


class ProfileItemsEquippedPayload(SteamModel):
    avatar_frame: ProfileItemEntry | None = None
    animated_avatar: ProfileItemEntry | None = None
    profile_background: ProfileItemEntry | None = None
    mini_profile_background: ProfileItemEntry | None = None


class ProfileItemsEquippedResponse(SteamModel):
    response: ProfileItemsEquippedPayload = Field(default_factory=ProfileItemsEquippedPayload)


class MiniprofileBackground(SteamModel):
    image: str = ""
    video_webm: str = Field(default="", alias="video/webm")
    video_mp4: str = Field(default="", alias="video/mp4")


class MiniprofileFavoriteBadge(SteamModel):
    icon: str = ""
    name: str = ""
    xp: int = 0


class MiniprofilePayload(SteamModel):
    level: int = 0
    level_class: str = ""
    avatar_url: str = ""
    avatar_frame: str = ""
    profile_background: MiniprofileBackground | None = None
    favorite_badge: MiniprofileFavoriteBadge | None = None


class YearReviewImage(SteamModel):
    name: str = ""
    url_path: str = ""


class YearReviewPayload(SteamModel):
    images: list[YearReviewImage] = Field(default_factory=list)


class YearReviewResponse(SteamModel):
    response: YearReviewPayload = Field(default_factory=YearReviewPayload)


class YearReviewShareResult(SteamModel):
    """年度回顾分享图响应：保留 X-eresult 以便区分未公开与服务端异常。"""

    eresult: int | None = None
    images: list[YearReviewImage] = Field(default_factory=list)


class ServerInfoPayload(SteamModel):
    servertime: int = 0
    servertimestring: str = ""
