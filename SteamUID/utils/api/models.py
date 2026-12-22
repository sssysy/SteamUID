"""Steam 各接口的响应结构声明。

只声明插件会读取的字段，Steam 多返回的字段在运行时忽略；标 total=False 的
结构表示字段可能缺失，调用方需自行做存在性判断。
"""

from typing import Literal, TypedDict


class BeginQrPayload(TypedDict, total=False):
    client_id: str
    challenge_url: str
    request_id: str
    interval: float
    version: int


class BeginQrResponse(TypedDict):
    response: BeginQrPayload


class QrPollPayload(TypedDict, total=False):
    refresh_token: str
    access_token: str
    account_name: str
    had_remote_interaction: bool
    new_challenge_url: str


class QrPollResponse(TypedDict):
    response: QrPollPayload


class QrChallenge(TypedDict):
    """一次扫码会话：二维码内容与轮询所需参数。"""

    client_id: str
    request_id: str
    challenge_url: str
    interval: float


class QrWaiting(TypedDict):
    """等待手机端确认：done 恒为 False，scanned 表示已扫码。"""

    done: Literal[False]
    scanned: bool


class QrReady(TypedDict):
    """已确认，拿到凭据。"""

    done: Literal[True]
    steamid64: str
    account_name: str
    access_token: str
    refresh_token: str


QrPollResult = QrWaiting | QrReady


class AccessTokenPayload(TypedDict, total=False):
    access_token: str
    refresh_token: str


class FinalizeTransferEntry(TypedDict, total=False):
    url: str
    params: dict[str, str]


class FinalizeLoginResponse(TypedDict, total=False):
    steamID: str
    redir: str
    transfer_info: list[FinalizeTransferEntry]


class AjaxRefreshResponse(TypedDict, total=False):
    success: bool
    login_url: str
    steamID: str
    nonce: str
    auth: str
    redir: str
    error: int


class SetTokenResponse(TypedDict, total=False):
    result: int
    rtExpiry: int


class PlayerSummary(TypedDict, total=False):
    steamid: str
    personaname: str
    profileurl: str
    avatar: str
    avatarmedium: str
    avatarfull: str
    avatarhash: str
    personastate: int
    communityvisibilitystate: int
    profilestate: int
    timecreated: int
    lastlogoff: int
    realname: str
    primaryclanid: str
    loccountrycode: str
    locstatecode: str
    loccityid: int
    gameid: str
    gameextrainfo: str
    gameserverip: str


class PlayerSummariesPayload(TypedDict, total=False):
    players: list[PlayerSummary]


class PlayerSummariesResponse(TypedDict, total=False):
    response: PlayerSummariesPayload


class FriendEntry(TypedDict, total=False):
    steamid: str
    relationship: str
    friend_since: int


class FriendListPayload(TypedDict, total=False):
    friends: list[FriendEntry]


class FriendListResponse(TypedDict, total=False):
    friendslist: FriendListPayload


class PlayerBan(TypedDict, total=False):
    SteamId: str
    CommunityBanned: bool
    VACBanned: bool
    NumberOfVACBans: int
    DaysSinceLastBan: int
    NumberOfGameBans: int
    EconomyBan: str


class PlayerBansPayload(TypedDict, total=False):
    players: list[PlayerBan]


class ResolveVanityPayload(TypedDict, total=False):
    steamid: str
    success: int
    message: str


class ResolveVanityResponse(TypedDict):
    response: ResolveVanityPayload


class OwnedGame(TypedDict, total=False):
    appid: int
    name: str
    playtime_forever: int
    playtime_2weeks: int
    playtime_windows_forever: int
    playtime_mac_forever: int
    playtime_linux_forever: int
    playtime_deck_forever: int
    rtime_last_played: int
    img_icon_url: str
    img_logo_url: str
    has_community_visible_stats: bool
    content_descriptorids: list[int]


class OwnedGamesPayload(TypedDict, total=False):
    game_count: int
    games: list[OwnedGame]


class OwnedGamesResponse(TypedDict):
    response: OwnedGamesPayload


class RecentlyPlayedGame(TypedDict, total=False):
    appid: int
    name: str
    playtime_2weeks: int
    playtime_forever: int
    img_icon_url: str
    playtime_windows_forever: int
    playtime_mac_forever: int
    playtime_linux_forever: int
    playtime_deck_forever: int


class RecentlyPlayedGamesPayload(TypedDict, total=False):
    total_count: int
    games: list[RecentlyPlayedGame]


class RecentlyPlayedGamesResponse(TypedDict):
    response: RecentlyPlayedGamesPayload


class PlayerAchievement(TypedDict, total=False):
    apiname: str
    achieved: int
    unlocktime: int
    name: str
    description: str


class PlayerStatsPayload(TypedDict, total=False):
    steamID: str
    gameName: str
    achievements: list[PlayerAchievement]
    success: bool
    error: str


class PlayerAchievementsResponse(TypedDict):
    playerstats: PlayerStatsPayload


class AchievementSchemaEntry(TypedDict, total=False):
    name: str
    defaultvalue: int
    displayName: str
    hidden: int
    description: str
    icon: str
    icongray: str


class GlobalAchievementPercentage(TypedDict, total=False):
    name: str
    percent: str


class AchievementPercentagesPayload(TypedDict, total=False):
    achievements: list[GlobalAchievementPercentage]


class AchievementPercentagesResponse(TypedDict, total=False):
    achievementpercentages: AchievementPercentagesPayload


class AvailableGameStats(TypedDict, total=False):
    achievements: list[AchievementSchemaEntry]


class SchemaGamePayload(TypedDict, total=False):
    gameName: str
    gameVersion: str
    availableGameStats: AvailableGameStats


class SchemaForGameResponse(TypedDict, total=False):
    game: SchemaGamePayload


class CurrentPlayersPayload(TypedDict, total=False):
    player_count: int
    result: int


class CurrentPlayersResponse(TypedDict):
    response: CurrentPlayersPayload


class ReleaseDate(TypedDict, total=False):
    coming_soon: bool
    date: str


class Platforms(TypedDict, total=False):
    windows: bool
    mac: bool
    linux: bool


class Genre(TypedDict, total=False):
    id: str
    description: str


class Category(TypedDict, total=False):
    id: int
    description: str


class Screenshot(TypedDict, total=False):
    id: int
    path_thumbnail: str
    path_full: str


MovieSource = TypedDict("MovieSource", {"max": str, "480": str, "720": str}, total=False)


class Movie(TypedDict, total=False):
    id: int
    name: str
    thumbnail: str
    webm: MovieSource
    mp4: MovieSource
    highlight: bool


class PriceOverview(TypedDict, total=False):
    currency: str
    initial: int
    final: int
    discount_percent: int
    initial_formatted: str
    final_formatted: str


class AugmentedPriceAmount(TypedDict):
    amount: float
    amountInt: int
    currency: str


class AugmentedDeal(TypedDict, total=False):
    price: AugmentedPriceAmount
    regular: AugmentedPriceAmount
    cut: int
    timestamp: str
    expiry: str | None


class AugmentedGamePrices(TypedDict, total=False):
    current: AugmentedDeal
    lowest: AugmentedDeal | None


class AugmentedPricesResponse(TypedDict, total=False):
    prices: dict[str, AugmentedGamePrices]


class Recommendations(TypedDict, total=False):
    total: int


class Metacritic(TypedDict, total=False):
    score: int
    url: str


class SupportInfo(TypedDict, total=False):
    url: str
    email: str


class ContentDescriptors(TypedDict, total=False):
    ids: list[int]
    # 无内容描述时 notes 为 null，标注成 str 会让整条详情缓存反序列化失败
    notes: str | None


class Requirements(TypedDict, total=False):
    minimum: str
    recommended: str


# 商店接口对不支持的平台返回空数组 []，故字段需同时承接对象与数组
PlatformRequirements = Requirements | list[Requirements]


class PackageGroupSub(TypedDict, total=False):
    text: str
    description: str
    price_in_cents_with_discount: int


class PackageGroup(TypedDict, total=False):
    name: str
    title: str
    description: str
    selection_text: str
    save_text: str
    # 商店对部分条目下发的 display_type 是字符串而非整数
    display_type: int | str
    is_recurring_subscription: str
    subs: list[PackageGroupSub]


class HighlightedAchievement(TypedDict, total=False):
    name: str
    path: str


class AchievementsInfo(TypedDict, total=False):
    total: int
    highlighted: list[HighlightedAchievement]


class AppDetailsData(TypedDict, total=False):
    type: str
    name: str
    steam_appid: int
    # 受年龄限制的部分条目下发的 required_age 是字符串
    required_age: int | str
    is_free: bool
    controller_support: str
    dlc: list[int]
    detailed_description: str
    about_the_game: str
    short_description: str
    supported_languages: str
    header_image: str
    capsule_image: str
    capsule_imagev5: str
    # 商店详情里 website 允许为 null，标注成 str 会让整条缓存反序列化失败
    website: str | None
    pc_requirements: PlatformRequirements
    mac_requirements: PlatformRequirements
    linux_requirements: PlatformRequirements
    developers: list[str]
    publishers: list[str]
    price_overview: PriceOverview
    packages: list[int]
    package_groups: list[PackageGroup]
    platforms: Platforms
    metacritic: Metacritic
    categories: list[Category]
    genres: list[Genre]
    screenshots: list[Screenshot]
    movies: list[Movie]
    recommendations: Recommendations
    achievements: AchievementsInfo
    release_date: ReleaseDate
    support_info: SupportInfo
    background: str
    background_raw: str
    content_descriptors: ContentDescriptors


class AppDetailsEntry(TypedDict, total=False):
    success: bool
    data: AppDetailsData


class ProfileItemEntry(TypedDict, total=False):
    communityitemid: str
    item_type: int
    item_title: str
    item_description: str
    image_small: str
    image_large: str


class ProfileItemsEquippedPayload(TypedDict, total=False):
    avatar_frame: ProfileItemEntry
    animated_avatar: ProfileItemEntry
    profile_background: ProfileItemEntry
    mini_profile_background: ProfileItemEntry


class ProfileItemsEquippedResponse(TypedDict, total=False):
    response: ProfileItemsEquippedPayload


MiniprofileBackground = TypedDict(
    "MiniprofileBackground",
    {"image": str, "video/webm": str, "video/mp4": str},
    total=False,
)


class MiniprofileFavoriteBadge(TypedDict, total=False):
    icon: str
    name: str
    xp: int


class MiniprofilePayload(TypedDict, total=False):
    level: int
    level_class: str
    avatar_url: str
    avatar_frame: str
    profile_background: MiniprofileBackground
    favorite_badge: MiniprofileFavoriteBadge


class StoreSearchPrice(TypedDict, total=False):
    currency: str
    initial: int
    final: int
    discount_percent: int


class StoreSearchItem(TypedDict, total=False):
    type: str
    id: int
    name: str
    tiny_image: str
    metascore: str
    price: StoreSearchPrice
    platforms: Platforms
    controller_support: str
    streamingvideo: bool


class StoreSearchResponse(TypedDict, total=False):
    total: int
    items: list[StoreSearchItem]


class StoreItemAssets(TypedDict, total=False):
    asset_url_format: str
    header: str
    main_capsule: str
    small_capsule: str


class StoreBrowseContext(TypedDict):
    """StoreBrowse 语境；榜单接口缺了它只会返回空 response。"""

    language: str
    country_code: str


class StoreItemDataRequest(TypedDict, total=False):
    """榜单条目申请字段：简介 / 封面 / 单次购买价，折扣另取商店详情。"""

    include_basic_info: bool
    include_assets: bool
    include_all_purchase_options: bool


class WeeklyTopSellersQuery(TypedDict, total=False):
    country_code: str
    context: StoreBrowseContext
    data_request: StoreItemDataRequest
    start_date: int
    page_start: int
    page_count: int


class ChartsQuery(TypedDict):
    """当前在线榜与本周活跃榜的请求体一致，共用一个结构。"""

    context: StoreBrowseContext
    data_request: StoreItemDataRequest


class StoreItemBasicInfo(TypedDict, total=False):
    short_description: str


class StorePurchaseOption(TypedDict, total=False):
    formatted_final_price: str
    formatted_original_price: str
    discount_pct: int


class StoreRelatedItems(TypedDict, total=False):
    parent_appid: int


class StoreBrowseItem(TypedDict, total=False):
    """StoreBrowse 条目：榜单与批量条目详情共用同一结构。"""

    id: int
    appid: int
    name: str
    item_type: int
    type: int
    success: int
    visible: bool
    is_free: bool
    related_items: StoreRelatedItems
    basic_info: StoreItemBasicInfo
    assets: StoreItemAssets
    # 区域不可售与免费游戏会返回 null，取价时要先判空
    best_purchase_option: StorePurchaseOption | None


class StoreItemID(TypedDict, total=False):
    appid: int
    packageid: int
    bundleid: int


class StoreItemsQuery(TypedDict, total=False):
    ids: list[StoreItemID]
    context: StoreBrowseContext
    data_request: StoreItemDataRequest


class StoreItemsPayload(TypedDict, total=False):
    store_items: list[StoreBrowseItem]


class StoreItemsResponse(TypedDict, total=False):
    response: StoreItemsPayload


class WeeklyTopSellerRank(TypedDict, total=False):
    rank: int
    appid: int
    item: StoreBrowseItem


class WeeklyTopSellersPayload(TypedDict, total=False):
    start_date: int
    ranks: list[WeeklyTopSellerRank]


class WeeklyTopSellersResponse(TypedDict):
    response: WeeklyTopSellersPayload


class ConcurrentPlayersRank(TypedDict, total=False):
    rank: int
    appid: int
    concurrent_in_game: int
    peak_in_game: int
    item: StoreBrowseItem


class ConcurrentPlayersPayload(TypedDict, total=False):
    last_update: int
    ranks: list[ConcurrentPlayersRank]


class ConcurrentPlayersResponse(TypedDict):
    response: ConcurrentPlayersPayload


class MostPlayedRank(TypedDict, total=False):
    rank: int
    appid: int
    last_week_rank: int
    peak_in_game: int
    item: StoreBrowseItem


class MostPlayedPayload(TypedDict, total=False):
    rollup_date: int
    ranks: list[MostPlayedRank]


class MostPlayedResponse(TypedDict):
    response: MostPlayedPayload


class StoreEventAnnouncementBody(TypedDict, total=False):
    gid: str
    clanid: str
    posterid: str
    headline: str
    body: str
    posttime: int
    updatetime: int


class StoreEvent(TypedDict, total=False):
    gid: str
    clanid: str
    event_name: str
    event_type: int
    rtime32_start_time: int
    rtime32_post_time: int
    rtime32_end_time: int
    jsondata: str
    announcement_body: StoreEventAnnouncementBody
    clan_image: str
    appid: int


class PartnerEventsResponse(TypedDict, total=False):
    events: list[StoreEvent]
    num_events: int


class WishlistItem(TypedDict, total=False):
    appid: int
    priority: int
    date_added: int


class WishlistPayload(TypedDict, total=False):
    items: list[WishlistItem]


class WishlistResponse(TypedDict, total=False):
    response: WishlistPayload


class WishlistMutationResponse(TypedDict, total=False):
    response: dict[str, bool]


class FamilyGroupForUserPayload(TypedDict, total=False):
    family_groupid: str
    is_not_member_of_any_group: bool


class FamilyGroupForUserResponse(TypedDict):
    response: FamilyGroupForUserPayload


class SharedLibraryApp(TypedDict, total=False):
    appid: int
    owner_steamids: list[str]
    name: str
    capsule_filename: str
    img_icon_hash: str
    exclude_reason: int
    rt_time_acquired: int
    rt_last_played: int
    rt_playtime: int
    app_type: int


class SharedLibraryAppsPayload(TypedDict, total=False):
    apps: list[SharedLibraryApp]
    owner_steamid: str


class SharedLibraryAppsResponse(TypedDict):
    response: SharedLibraryAppsPayload


class YearReviewImage(TypedDict, total=False):
    name: str
    url_path: str


class YearReviewPayload(TypedDict, total=False):
    images: list[YearReviewImage]


class YearReviewResponse(TypedDict):
    response: YearReviewPayload


class YearReviewShareResult(TypedDict):
    """年度回顾分享图响应：保留 X-eresult 以便区分未公开与服务端异常。"""

    eresult: int | None
    images: list[YearReviewImage]


class ServerInfoPayload(TypedDict, total=False):
    servertime: int
    servertimestring: str


class PurchaseReceiptLineItem(TypedDict, total=False):
    line_item_description: str
    line_item_type: int
    transactionid: str


class PurchaseReceiptInfo(TypedDict, total=False):
    line_items: list[PurchaseReceiptLineItem]


class RegisterCdKeyResponse(TypedDict, total=False):
    success: int
    purchase_result_details: int
    purchase_receipt_info: PurchaseReceiptInfo


class DiscoveryQueueResponse(TypedDict, total=False):
    queue: list[int]


class GridDbAuthor(TypedDict, total=False):
    name: str
    steam64: str
    avatar: str


class GridDbGrid(TypedDict, total=False):
    id: int
    score: int
    style: str
    width: int
    height: int
    nsfw: bool
    humor: bool
    language: str
    url: str
    thumb: str
    tags: list[str]
    author: GridDbAuthor


class GridDbGridsResponse(TypedDict, total=False):
    success: bool
    page: int
    total: int
    limit: int
    data: list[GridDbGrid]


class GridDbBatchEntry(TypedDict, total=False):
    id: int
    success: bool
    status: int
    data: list[GridDbGrid]


class GridDbBatchResponse(TypedDict, total=False):
    success: bool
    data: list[GridDbBatchEntry]


class PicsManifest(TypedDict, total=False):
    gid: str
    size: str
    download: str


class PicsBranch(TypedDict, total=False):
    buildid: str
    timeupdated: str
    description: str
    pwdrequired: str


class PicsDepot(TypedDict, total=False):
    manifests: dict[str, PicsManifest]
    sharedinstall: str
    depotfromapp: str
    dlcappid: str
    maxsize: str
    config: dict[str, str]
    branches: dict[str, PicsBranch]
    baselanguages: list[str]


class PicsCommon(TypedDict, total=False):
    name: str
    name_localized: dict[str, str]
    icon: str
    header_image: dict[str, str]
    type: str
    oslist: str
    gameid: str


class PicsConfig(TypedDict, total=False):
    installdir: str
    launch: dict[str, str]


class PicsAppEntry(TypedDict, total=False):
    appid: str
    common: PicsCommon
    config: PicsConfig
    depots: dict[str, PicsDepot]


class PicsInfoResponse(TypedDict, total=False):
    status: str
    data: dict[str, PicsAppEntry]
