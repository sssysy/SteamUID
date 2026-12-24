"""Steam 商店详情、搜索、StoreBrowse、公告、CDKey 与探索队列模型。"""

from pydantic import Field, field_validator

from .base import SteamModel


class ReleaseDate(SteamModel):
    coming_soon: bool = False
    date: str = ""


class Platforms(SteamModel):
    windows: bool = False
    mac: bool = False
    linux: bool = False


class Genre(SteamModel):
    id: str = ""
    description: str = ""


class Category(SteamModel):
    id: int = 0
    description: str = ""


class Screenshot(SteamModel):
    id: int = 0
    path_thumbnail: str = ""
    path_full: str = ""


class MovieSource(SteamModel):
    max: str = ""
    p480: str = Field(default="", alias="480")
    p720: str = Field(default="", alias="720")


class Movie(SteamModel):
    id: int = 0
    name: str = ""
    thumbnail: str = ""
    webm: MovieSource | None = None
    mp4: MovieSource | None = None
    highlight: bool = False


class PriceOverview(SteamModel):
    currency: str = ""
    initial: int = 0
    final: int = 0
    discount_percent: int = 0
    initial_formatted: str = ""
    final_formatted: str = ""


class Recommendations(SteamModel):
    total: int = 0


class Metacritic(SteamModel):
    score: int = 0
    url: str = ""


class SupportInfo(SteamModel):
    url: str = ""
    email: str = ""


class ContentDescriptors(SteamModel):
    ids: list[int] = Field(default_factory=list)
    # 无内容描述时 notes 为 null，允许 None 避免详情反序列化失败
    notes: str | None = None


class Requirements(SteamModel):
    minimum: str = ""
    recommended: str = ""


class PackageGroupSub(SteamModel):
    text: str = ""
    description: str = ""
    price_in_cents_with_discount: int = 0


class PackageGroup(SteamModel):
    name: str = ""
    title: str = ""
    description: str = ""
    selection_text: str = ""
    save_text: str = ""
    # 商店对部分条目下发的 display_type 是字符串而非整数
    display_type: int | str = 0
    is_recurring_subscription: str = ""
    subs: list[PackageGroupSub] = Field(default_factory=list)


class HighlightedAchievement(SteamModel):
    name: str = ""
    path: str = ""


class AchievementsInfo(SteamModel):
    total: int = 0
    highlighted: list[HighlightedAchievement] = Field(default_factory=list)


class AppDetailsData(SteamModel):
    type: str = ""
    name: str = ""
    steam_appid: int = 0
    # 受年龄限制的部分条目下发的 required_age 是字符串
    required_age: int | str = 0
    is_free: bool = False
    controller_support: str = ""
    dlc: list[int] = Field(default_factory=list)
    detailed_description: str = ""
    about_the_game: str = ""
    short_description: str = ""
    supported_languages: str = ""
    header_image: str = ""
    capsule_image: str = ""
    capsule_imagev5: str = ""
    # 商店详情里 website 允许为 null
    website: str | None = None
    pc_requirements: Requirements | None = None
    mac_requirements: Requirements | None = None
    linux_requirements: Requirements | None = None
    developers: list[str] = Field(default_factory=list)
    publishers: list[str] = Field(default_factory=list)
    price_overview: PriceOverview | None = None
    packages: list[int] = Field(default_factory=list)
    package_groups: list[PackageGroup] = Field(default_factory=list)
    platforms: Platforms | None = None
    metacritic: Metacritic | None = None
    categories: list[Category] = Field(default_factory=list)
    genres: list[Genre] = Field(default_factory=list)
    screenshots: list[Screenshot] = Field(default_factory=list)
    movies: list[Movie] = Field(default_factory=list)
    recommendations: Recommendations | None = None
    achievements: AchievementsInfo | None = None
    release_date: ReleaseDate | None = None
    support_info: SupportInfo | None = None
    background: str = ""
    background_raw: str = ""
    content_descriptors: ContentDescriptors | None = None

    @field_validator("pc_requirements", "mac_requirements", "linux_requirements", mode="before")
    @classmethod
    def _normalize_requirements(cls, value: object) -> object:
        # 商店接口对不支持的平台返回空数组 []，归一为 None
        if isinstance(value, list):
            return value[0] if value else None
        return value


class AppDetailsEntry(SteamModel):
    success: bool = False
    data: AppDetailsData | None = None

    @field_validator("data", mode="before")
    @classmethod
    def _normalize_empty_data(cls, value: object) -> object:
        # 批量查价遇免费或无价条目时 data 可能为空列表 []
        if isinstance(value, list):
            return None
        return value


class StoreSearchPrice(SteamModel):
    currency: str = ""
    initial: int = 0
    final: int = 0
    discount_percent: int = 0


class StoreSearchItem(SteamModel):
    type: str = ""
    id: int = 0
    name: str = ""
    tiny_image: str = ""
    metascore: str = ""
    price: StoreSearchPrice | None = None
    platforms: Platforms | None = None
    controller_support: str = ""
    streamingvideo: bool = False


class StoreSearchResponse(SteamModel):
    total: int = 0
    items: list[StoreSearchItem] = Field(default_factory=list)


class StoreItemAssets(SteamModel):
    asset_url_format: str = ""
    header: str = ""
    main_capsule: str = ""
    small_capsule: str = ""


class StoreBrowseContext(SteamModel):
    """StoreBrowse 语境；榜单接口缺了它只会返回空 response。"""

    language: str
    country_code: str


class StoreItemDataRequest(SteamModel):
    """榜单条目申请字段：简介 / 封面 / 单次购买价，折扣另取商店详情。"""

    include_basic_info: bool = False
    include_assets: bool = False
    include_all_purchase_options: bool = False


class StoreItemBasicInfo(SteamModel):
    short_description: str = ""


class StorePurchaseOption(SteamModel):
    formatted_final_price: str = ""
    formatted_original_price: str = ""
    discount_pct: int = 0


class StoreRelatedItems(SteamModel):
    parent_appid: int = 0


class StoreBrowseItem(SteamModel):
    """StoreBrowse 条目：榜单与批量条目详情共用同一结构。"""

    id: int = 0
    appid: int = 0
    name: str = ""
    item_type: int = 0
    type: int = 0
    success: int = 0
    visible: bool = False
    is_free: bool = False
    related_items: StoreRelatedItems | None = None
    basic_info: StoreItemBasicInfo | None = None
    assets: StoreItemAssets | None = None
    # 区域不可售与免费游戏会返回 null，取价时要先判空
    best_purchase_option: StorePurchaseOption | None = None


class StoreItemID(SteamModel):
    appid: int | None = None
    packageid: int | None = None
    bundleid: int | None = None


class StoreItemsQuery(SteamModel):
    ids: list[StoreItemID] = Field(default_factory=list)
    context: StoreBrowseContext
    data_request: StoreItemDataRequest


class StoreItemsPayload(SteamModel):
    store_items: list[StoreBrowseItem] = Field(default_factory=list)


class StoreItemsResponse(SteamModel):
    response: StoreItemsPayload = Field(default_factory=StoreItemsPayload)


class StoreEventAnnouncementBody(SteamModel):
    gid: str = ""
    clanid: str = ""
    posterid: str = ""
    headline: str = ""
    body: str = ""
    posttime: int = 0
    updatetime: int = 0


class StoreEvent(SteamModel):
    gid: str = ""
    clanid: str = ""
    event_name: str = ""
    event_type: int = 0
    rtime32_start_time: int = 0
    rtime32_post_time: int = 0
    rtime32_end_time: int = 0
    jsondata: str = ""
    announcement_body: StoreEventAnnouncementBody | None = None
    clan_image: str = ""
    appid: int = 0


class PartnerEventsResponse(SteamModel):
    events: list[StoreEvent] = Field(default_factory=list)
    num_events: int = 0


class PurchaseReceiptLineItem(SteamModel):
    line_item_description: str = ""
    line_item_type: int = 0
    transactionid: str = ""


class PurchaseReceiptInfo(SteamModel):
    line_items: list[PurchaseReceiptLineItem] = Field(default_factory=list)


class RegisterCdKeyResponse(SteamModel):
    success: int = 0
    purchase_result_details: int = 0
    purchase_receipt_info: PurchaseReceiptInfo | None = None


class DiscoveryQueueResponse(SteamModel):
    queue: list[int] = Field(default_factory=list)
