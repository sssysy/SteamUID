"""第三方数据源模型：Augmented Steam / SteamGridDB / SteamCMD PICS。"""

from pydantic import Field, field_validator, model_validator

from .base import SteamModel


class AugmentedPricesRequest(SteamModel):
    country: str
    apps: list[int]
    subs: list[int] = Field(default_factory=list)
    bundles: list[int] = Field(default_factory=list)
    voucher: bool = True
    shops: list[int] = Field(default_factory=list)


class AugmentedPriceAmount(SteamModel):
    amount: float
    amountInt: int
    currency: str


class AugmentedDeal(SteamModel):
    price: AugmentedPriceAmount | None = None
    regular: AugmentedPriceAmount | None = None
    cut: int = 0
    timestamp: str = ""
    expiry: str | None = None


class AugmentedGamePrices(SteamModel):
    current: AugmentedDeal | None = None
    lowest: AugmentedDeal | None = None


class AugmentedPricesResponse(SteamModel):
    prices: dict[str, AugmentedGamePrices] = Field(default_factory=dict)


class GridDbAuthor(SteamModel):
    name: str = ""
    steam64: str = ""
    avatar: str = ""


class GridDbGrid(SteamModel):
    id: int = 0
    score: int = 0
    style: str = ""
    width: int = 0
    height: int = 0
    nsfw: bool = False
    humor: bool = False
    language: str = ""
    url: str = ""
    thumb: str = ""
    tags: list[str] = Field(default_factory=list)
    author: GridDbAuthor | None = None


class GridDbGridsResponse(SteamModel):
    success: bool = False
    page: int = 0
    total: int = 0
    limit: int = 0
    data: list[GridDbGrid] = Field(default_factory=list)


class GridDbBatchEntry(SteamModel):
    id: int = 0
    success: bool = False
    status: int = 0
    data: list[GridDbGrid] = Field(default_factory=list)


class GridDbBatchResponse(SteamModel):
    success: bool = False
    data: list[GridDbBatchEntry] = Field(default_factory=list)


class PicsManifest(SteamModel):
    gid: str = ""
    size: str = ""
    download: str = ""

    @model_validator(mode="before")
    @classmethod
    def _coerce_string_gid(cls, value: object) -> object:
        # 少数老应用的 manifest 分支值直接是 gid 字符串
        if isinstance(value, str):
            return {"gid": value}
        return value


class PicsBranch(SteamModel):
    buildid: str = ""
    timeupdated: str = ""
    description: str = ""
    pwdrequired: str = ""


class PicsDepot(SteamModel):
    manifests: dict[str, PicsManifest] = Field(default_factory=dict)
    sharedinstall: str | None = None
    depotfromapp: str | None = None
    dlcappid: str = ""
    maxsize: str = ""
    config: dict[str, str] = Field(default_factory=dict)

    @field_validator("config", mode="before")
    @classmethod
    def _filter_str_config(cls, value: object) -> object:
        if not isinstance(value, dict):
            return {}
        return {str(k): str(v) for k, v in value.items() if isinstance(v, (str, int, float))}


class PicsDepots(SteamModel):
    """PICS depots 异构字典的规整视图：分离 branches 与数字 depot 条目。"""

    branches: dict[str, PicsBranch] = Field(default_factory=dict)
    baselanguages: str = ""
    entries: dict[str, PicsDepot] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _split_depots(cls, value: object) -> object:
        if not isinstance(value, dict):
            return value
        # 已经是规整结构时直接放行，兼容二次校验或模型构造
        if "entries" in value and not any(isinstance(k, str) and k.isdigit() for k in value):
            return value

        branches: dict[str, object] = {}
        raw_branches = value["branches"] if "branches" in value else None
        if isinstance(raw_branches, dict):
            branches = {str(k): v for k, v in raw_branches.items() if isinstance(v, dict)}

        raw_langs = value["baselanguages"] if "baselanguages" in value else ""
        baselanguages = raw_langs if isinstance(raw_langs, str) else ""

        entries: dict[str, object] = {}
        for key, item in value.items():
            if isinstance(key, str) and key.isdigit() and isinstance(item, dict):
                entries[key] = item

        return {
            "branches": branches,
            "baselanguages": baselanguages,
            "entries": entries,
        }


class PicsLibraryHeader(SteamModel):
    image: dict[str, str] = Field(default_factory=dict)
    image2x: dict[str, str] = Field(default_factory=dict)

    @field_validator("image", "image2x", mode="before")
    @classmethod
    def _coerce_localized_map(cls, value: object) -> object:
        if not isinstance(value, dict):
            return {}
        return {str(k): v for k, v in value.items() if isinstance(v, str)}


class PicsLibraryAssetsFull(SteamModel):
    library_header: PicsLibraryHeader | None = None

    @field_validator("library_header", mode="before")
    @classmethod
    def _coerce_library_header(cls, value: object) -> object:
        if not isinstance(value, dict):
            return None
        return value


class PicsCommon(SteamModel):
    name: str = ""
    name_localized: dict[str, str] = Field(default_factory=dict)
    icon: str = ""
    header_image: dict[str, str] = Field(default_factory=dict)
    library_assets_full: PicsLibraryAssetsFull | None = None
    type: str = ""
    oslist: str = ""
    gameid: str = ""

    @field_validator("header_image", "name_localized", mode="before")
    @classmethod
    def _coerce_localized_map(cls, value: object) -> object:
        # 极少数条目把 header_image 写成单字符串而非语言字典
        if isinstance(value, str):
            return {"english": value} if value else {}
        if not isinstance(value, dict):
            return {}
        return {str(k): v for k, v in value.items() if isinstance(v, str)}

    @field_validator("library_assets_full", mode="before")
    @classmethod
    def _coerce_library_assets(cls, value: object) -> object:
        if not isinstance(value, dict):
            return None
        return value


class PicsConfig(SteamModel):
    installdir: str = ""


class PicsAppEntry(SteamModel):
    appid: str = ""
    common: PicsCommon | None = None
    config: PicsConfig | None = None
    depots: PicsDepots | None = None


class PicsInfoResponse(SteamModel):
    status: str = ""
    data: dict[str, PicsAppEntry] = Field(default_factory=dict)
