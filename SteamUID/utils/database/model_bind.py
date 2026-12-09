"""Steam 用户全局绑定表与全部处理逻辑。"""

import asyncio
from typing import Literal, TypeVar, Optional, Sequence, ParamSpec, NamedTuple
from functools import wraps
from dataclasses import dataclass
from collections.abc import Mapping, Callable, Awaitable

from sqlmodel import Field, SQLModel, col, select
from sqlalchemy import Index, UniqueConstraint, text, delete, update, inspect
from sqlalchemy.engine import Connection, CursorResult
from sqlalchemy.ext.asyncio import AsyncSession

from gsuid_core.logger import logger
from gsuid_core.utils.database import base_models
from gsuid_core.webconsole.mount_app import PageSchema, GsAdminModel, site
from gsuid_core.utils.database.base_models import Bind, with_session

from .model_auth import SteamAuth
from .model_poll import SteamPoll

T_SteamUserBind = TypeVar("T_SteamUserBind", bound="SteamUserBind")
P = ParamSpec("P")
R = TypeVar("R")

_TAG = "[Steam·数据迁移]"
_MIGRATION_TASK = "数据迁移"
_MIGRATION_KEY = "global_bind_v1"
_ready = False
_ready_lock: asyncio.Lock | None = None
_ready_loop: asyncio.AbstractEventLoop | None = None

# 旧表 steambind 仅用于一次性绑定迁移与 1.0 订阅迁移只读扫描
_LEGACY_TABLE = "steambind"
_LEGACY_BIND_COLUMNS: tuple[str, ...] = ("id", "user_id", "bot_id", "steamid64")
_LEGACY_REQUIRED_COLUMNS: tuple[str, ...] = (
    "user_id",
    "bot_id",
    "user_type",
    "group_id",
    "steamid64",
    "push_start_game",
    "push_end_game",
    "push_archivement",
)
# 可选列：旧库可能没有，缺列按空值处理，有列但类型异常则整行丢弃
_LEGACY_OPTIONAL_COLUMNS: tuple[str, ...] = ("WS_BOT_ID", "bot_self_id")


@dataclass(frozen=True)
class LegacyPushRow:
    """1.0 遗留 steambind 行，字段全部通过校验后才会构造出来。"""

    user_id: str
    bot_id: str
    bot_self_id: str
    user_type: Literal["group", "direct"]
    group_id: str | None
    steamid64: str
    WS_BOT_ID: str | None
    push_start_game: bool
    push_end_game: bool
    push_archivement: bool


class LegacyPushScan(NamedTuple):
    """一次遗留开关扫描：是否具备 1.0 列、可迁移行、被跳过的异常行数。"""

    has_legacy_columns: bool
    rows: list[LegacyPushRow]
    skipped: int


class LegacyBindMigrationResult(NamedTuple):
    """旧 steambind 迁移结果：是否跳过、有无旧表、迁入数、同人合并数、异人冲突数、已存在跳过数。"""

    skipped: bool
    has_legacy_table: bool
    migrated: int
    merged: int
    conflicts: int
    existing: int


@dataclass(frozen=True)
class _LegacyBindRow:
    """旧 steambind 中用于迁移到全局绑定表的单行数据。"""

    row_id: int
    user_id: str
    bot_id: str
    group_id: str
    steamid64: str
    is_main_id: bool


@dataclass(frozen=True)
class _MergedBindCandidate:
    """按 (bot_id, steamid64) 去重合并后的单条候选记录。"""

    user_id: str
    bot_id: str
    steamid64: str
    groups: str
    is_main_id: bool
    first_id: int
    last_id: int


def split_groups(raw: str | None) -> list[str]:
    """把下划线拼接的群号串拆成保序去重列表。"""
    if not raw:
        return []
    return list(dict.fromkeys(part for part in raw.split("_") if part))


def merge_groups(*raws: str | None) -> str:
    """合并多份群号串并保序去重。"""
    merged: list[str] = []
    for raw in raws:
        for group_id in split_groups(raw):
            if group_id not in merged:
                merged.append(group_id)
    return "_".join(merged)


def has_group(raw: str | None, group_id: str) -> bool:
    """精确判断群号串是否包含目标 group_id，避免子串误命中。"""
    return bool(group_id) and group_id in split_groups(raw)


def _legacy_columns(sync_conn: Connection) -> list[str]:
    """steambind 的实际列名；表不存在时为空。"""
    inspector = inspect(sync_conn)
    if _LEGACY_TABLE not in inspector.get_table_names():
        return []
    names: list[str] = []
    for column in inspector.get_columns(_LEGACY_TABLE):
        name = column["name"]
        if isinstance(name, str):
            names.append(name)
    return names


def _as_text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _as_int(value: object) -> int | None:
    if isinstance(value, bool):
        return None
    return value if isinstance(value, int) else None


def _as_flag(value: object) -> bool | None:
    """SQLite 的 BOOLEAN 落盘为 0/1；非布尔非整型视为异常。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    return None


def _optional_text(raw: Mapping[str, object], columns: frozenset[str], key: str) -> tuple[bool, str | None]:
    """可选文本列：未取到列返回 (True, None)，列存在但类型异常返回 (False, None)。"""
    if key not in columns:
        return True, None
    value = raw[key]
    if value is None:
        return True, None
    if isinstance(value, str):
        return True, value
    return False, None


def _to_legacy_row(raw: Mapping[str, object], columns: frozenset[str]) -> LegacyPushRow | None:
    """逐字段校验；任一必需字段异常即整行丢弃。"""
    user_id = _as_text(raw["user_id"])
    bot_id = _as_text(raw["bot_id"])
    steamid64 = _as_text(raw["steamid64"])
    if not user_id or not bot_id or not steamid64:
        return None

    user_type = _as_text(raw["user_type"])
    group_id = _as_text(raw["group_id"])
    if user_type == "group":
        if not group_id:
            return None
    elif user_type == "direct":
        group_id = group_id or None
    else:
        return None

    ws_ok, ws_bot_id = _optional_text(raw, columns, "WS_BOT_ID")
    self_ok, bot_self_id = _optional_text(raw, columns, "bot_self_id")
    if not ws_ok or not self_ok:
        return None

    start = _as_flag(raw["push_start_game"])
    end = _as_flag(raw["push_end_game"])
    achievement = _as_flag(raw["push_archivement"])
    if start is None or end is None or achievement is None:
        return None

    return LegacyPushRow(
        user_id=user_id,
        bot_id=bot_id,
        bot_self_id=bot_self_id or "",
        user_type=user_type,
        group_id=group_id,
        steamid64=steamid64,
        WS_BOT_ID=ws_bot_id,
        push_start_game=start,
        push_end_game=end,
        push_archivement=achievement,
    )


def _to_legacy_bind_row(raw: Mapping[str, object], columns: frozenset[str]) -> _LegacyBindRow | None:
    """校验旧 steambind 的绑定字段，缺失核心字段的行跳过。"""
    row_id = _as_int(raw["id"])
    user_id = _as_text(raw["user_id"])
    bot_id = _as_text(raw["bot_id"])
    steamid64 = _as_text(raw["steamid64"])
    if row_id is None or not user_id or not bot_id or not steamid64:
        return None

    group_raw = raw["group_id"] if "group_id" in columns else None
    group_id = group_raw if isinstance(group_raw, str) else ""
    main_raw = raw["is_main_id"] if "is_main_id" in columns else False
    is_main = _as_flag(main_raw)
    return _LegacyBindRow(
        row_id=row_id,
        user_id=user_id,
        bot_id=bot_id,
        group_id=group_id,
        steamid64=steamid64,
        is_main_id=bool(is_main) if is_main is not None else False,
    )


def _merge_legacy_rows(rows: Sequence[_LegacyBindRow]) -> tuple[list[_MergedBindCandidate], int, int]:
    """按 (bot_id, steamid64) 去重合并；多用户冲突保留最新绑定（最大 id）。"""
    by_steamid: dict[tuple[str, str], list[_LegacyBindRow]] = {}
    for row in rows:
        key = (row.bot_id, row.steamid64)
        if key in by_steamid:
            by_steamid[key].append(row)
        else:
            by_steamid[key] = [row]

    candidates: list[_MergedBindCandidate] = []
    merged = 0
    conflicts = 0
    for (bot_id, steamid64), group in by_steamid.items():
        winner_user_id = group[-1].user_id
        dropped_users = list(dict.fromkeys(r.user_id for r in group if r.user_id != winner_user_id))
        if dropped_users:
            conflicts += len(dropped_users)
            logger.warning(
                f"{_TAG} Steam账号 {steamid64} (bot={bot_id}) 存在多用户绑定冲突，"
                f"保留最新用户 {winner_user_id}，忽略旧用户 {','.join(dropped_users)}"
            )

        owner_rows = [r for r in group if r.user_id == winner_user_id]
        if len(owner_rows) > 1:
            merged += len(owner_rows) - 1

        candidates.append(
            _MergedBindCandidate(
                user_id=winner_user_id,
                bot_id=bot_id,
                steamid64=steamid64,
                groups=merge_groups(*(r.group_id for r in owner_rows)),
                is_main_id=any(r.is_main_id for r in owner_rows),
                first_id=owner_rows[0].row_id,
                last_id=owner_rows[-1].row_id,
            )
        )
    return candidates, merged, conflicts


def _get_ready_lock() -> asyncio.Lock:
    """锁绑定当前事件循环，避免多次 asyncio.run 复用旧循环锁。"""
    global _ready_lock, _ready_loop
    loop = asyncio.get_running_loop()
    if _ready_lock is None or _ready_loop is not loop:
        _ready_lock = asyncio.Lock()
        _ready_loop = loop
    return _ready_lock


async def _ensure_tables() -> None:
    """定向建表（幂等），热重载跳过框架 create_all 时也能立刻就绪。"""
    tables = [
        SQLModel.metadata.tables["steamuserbind"],
        SQLModel.metadata.tables["steampoll"],
    ]
    async with base_models.engine.begin() as conn:
        await conn.run_sync(lambda sync_conn: SQLModel.metadata.create_all(sync_conn, tables=tables, checkfirst=True))


def _require_ready(func: Callable[P, Awaitable[R]]) -> Callable[P, Awaitable[R]]:
    """在开启数据库会话前确保新表已建且旧数据迁移完成。"""

    @wraps(func)
    async def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        await SteamUserBind.ensure_ready()
        return await func(*args, **kwargs)

    return wrapper


class SteamUserBind(Bind, table=True):
    """用户与 steamid64 的全局绑定；同 bot 下 steamid64 唯一，group_id 存活跃群列表。"""

    __table_args__ = (
        UniqueConstraint("bot_id", "steamid64", name="uq_steamuserbind_bot_steamid"),
        Index("ix_steamuserbind_user_bot", "user_id", "bot_id"),
        {"extend_existing": True},
    )

    steamid64: str = Field(default="", index=True, title="SteamID64")
    is_main_id: bool = Field(default=False, title="是否主ID")

    @classmethod
    async def ensure_ready(cls: type[T_SteamUserBind]) -> None:
        """确保新表已建且旧表已完成一次性迁移；就绪后零开销返回。"""
        global _ready
        if _ready:
            return
        async with _get_ready_lock():
            if _ready:
                return
            await _ensure_tables()
            result = await cls._migrate_from_legacy_body(force=False)
            if not result.skipped and (result.migrated or result.merged or result.conflicts):
                logger.info(
                    f"{_TAG} 全局绑定迁移完成：迁入 {result.migrated} 条、"
                    f"同人合并 {result.merged} 条、异人冲突覆盖 {result.conflicts} 条"
                )
            _ready = True

    @classmethod
    @_require_ready
    @with_session
    async def upsert_bind(
        cls: type[T_SteamUserBind],
        session: AsyncSession,
        user_id: str,
        bot_id: str,
        steamid64: str,
        group_id: str = "",
        is_main_id: bool = True,
        replace_owner: bool = False,
    ) -> Optional[str]:
        """写入或转移绑定；返回被覆盖的旧归属 user_id（无覆盖返回 None）。"""
        existing = (
            (await session.execute(select(cls).where(col(cls.bot_id) == bot_id, col(cls.steamid64) == steamid64)))
            .scalars()
            .first()
        )

        replaced_user_id: str | None = None
        if existing is not None and existing.user_id != user_id:
            if not replace_owner:
                raise ValueError("该账户已被其他用户绑定")
            replaced_user_id = existing.user_id
            old_was_main = existing.is_main_id
            # 必须先 flush 释放 (bot_id, steamid64) 唯一约束槽位，再插入新归属行
            await session.delete(existing)
            await session.flush()
            if old_was_main:
                old_remaining = (
                    (
                        await session.execute(
                            select(cls)
                            .where(col(cls.user_id) == replaced_user_id, col(cls.bot_id) == bot_id)
                            .order_by(col(cls.id).asc())
                        )
                    )
                    .scalars()
                    .first()
                )
                if old_remaining is not None:
                    old_remaining.is_main_id = True
                    session.add(old_remaining)
            existing = None

        user_rows = list(
            (
                await session.execute(
                    select(cls)
                    .where(col(cls.user_id) == user_id, col(cls.bot_id) == bot_id)
                    .order_by(col(cls.id).asc())
                )
            )
            .scalars()
            .all()
        )
        merged_groups = merge_groups(*(row.group_id for row in user_rows), group_id)

        if existing is None:
            make_main = is_main_id or not user_rows
            for row in user_rows:
                changed = False
                if row.group_id != merged_groups:
                    row.group_id = merged_groups
                    changed = True
                if make_main and row.is_main_id:
                    row.is_main_id = False
                    changed = True
                if changed:
                    session.add(row)
            session.add(
                cls(
                    user_id=user_id,
                    bot_id=bot_id,
                    group_id=merged_groups,
                    steamid64=steamid64,
                    is_main_id=make_main,
                )
            )
            return replaced_user_id

        for row in user_rows:
            changed = False
            if row.group_id != merged_groups:
                row.group_id = merged_groups
                changed = True
            if is_main_id and row.id != existing.id and row.is_main_id:
                row.is_main_id = False
                changed = True
            if changed:
                session.add(row)
        existing.group_id = merged_groups
        if is_main_id:
            existing.is_main_id = True
        session.add(existing)
        return replaced_user_id

    @classmethod
    @_require_ready
    @with_session
    async def add_group(
        cls: type[T_SteamUserBind],
        session: AsyncSession,
        user_id: str,
        bot_id: str,
        group_id: str,
    ) -> None:
        """把当前群号追加到该用户的全部绑定行，已有则跳过。"""
        if not group_id:
            return
        rows = list(
            (await session.execute(select(cls).where(col(cls.user_id) == user_id, col(cls.bot_id) == bot_id)))
            .scalars()
            .all()
        )
        if not rows:
            return
        merged = merge_groups(*(row.group_id for row in rows), group_id)
        for row in rows:
            if row.group_id != merged:
                row.group_id = merged
                session.add(row)

    @classmethod
    @_require_ready
    @with_session
    async def get_binds_by_user(
        cls: type[T_SteamUserBind],
        session: AsyncSession,
        user_id: str,
        bot_id: str,
    ) -> list[T_SteamUserBind]:
        result = await session.execute(
            select(cls).where(col(cls.user_id) == user_id, col(cls.bot_id) == bot_id).order_by(col(cls.id).asc())
        )
        return list(result.scalars().all())

    @classmethod
    @_require_ready
    @with_session
    async def get_bind_by_steamid(
        cls: type[T_SteamUserBind],
        session: AsyncSession,
        bot_id: str,
        steamid64: str,
    ) -> Optional[T_SteamUserBind]:
        result = await session.execute(select(cls).where(col(cls.bot_id) == bot_id, col(cls.steamid64) == steamid64))
        return result.scalars().first()

    @classmethod
    @_require_ready
    @with_session
    async def get_binds_by_group(
        cls: type[T_SteamUserBind],
        session: AsyncSession,
        bot_id: str,
        group_id: str,
    ) -> list[T_SteamUserBind]:
        """取该群号下的全部绑定；contains 粗筛后按 _ 精确匹配，防子串误命中。"""
        if not group_id:
            return []
        result = await session.execute(
            select(cls)
            .where(col(cls.bot_id) == bot_id, col(cls.group_id).contains(group_id))
            .order_by(col(cls.id).asc())
        )
        return [row for row in result.scalars().all() if has_group(row.group_id, group_id)]

    @classmethod
    @_require_ready
    @with_session
    async def get_main_bind(
        cls: type[T_SteamUserBind],
        session: AsyncSession,
        user_id: str,
        bot_id: str,
    ) -> Optional[T_SteamUserBind]:
        result = await session.execute(
            select(cls).where(
                col(cls.user_id) == user_id,
                col(cls.bot_id) == bot_id,
                col(cls.is_main_id).is_(True),
            )
        )
        return result.scalars().first()

    @classmethod
    @_require_ready
    @with_session
    async def set_main_id(
        cls: type[T_SteamUserBind],
        session: AsyncSession,
        user_id: str,
        bot_id: str,
        steamid64: str,
    ) -> bool:
        """切换主ID；目标不在该用户绑定里时返回 False 且不改动。"""
        target = await session.execute(
            select(cls).where(
                col(cls.user_id) == user_id,
                col(cls.bot_id) == bot_id,
                col(cls.steamid64) == steamid64,
            )
        )
        if target.scalars().first() is None:
            return False

        scope = (col(cls.user_id) == user_id, col(cls.bot_id) == bot_id)
        await session.execute(update(cls).where(*scope, col(cls.is_main_id).is_(True)).values(is_main_id=False))
        await session.execute(update(cls).where(*scope, col(cls.steamid64) == steamid64).values(is_main_id=True))
        return True

    @classmethod
    @_require_ready
    @with_session
    async def get_all_steamids(
        cls: type[T_SteamUserBind],
        session: AsyncSession,
    ) -> list[str]:
        result = await session.execute(select(col(cls.steamid64)).distinct())
        return list(result.scalars().all())

    @classmethod
    @_require_ready
    @with_session
    async def delete_bind(
        cls: type[T_SteamUserBind],
        session: AsyncSession,
        user_id: str,
        bot_id: str,
        steamid64: str,
    ) -> int:
        """解绑；若解绑后失去主账号则补设首位为主账号，全库无引用时连带删登录凭据。"""
        result = await session.execute(
            delete(cls).where(
                col(cls.user_id) == user_id,
                col(cls.bot_id) == bot_id,
                col(cls.steamid64) == steamid64,
            )
        )
        deleted = result.rowcount if isinstance(result, CursorResult) else 0
        if deleted > 0:
            user_rows = list(
                (
                    await session.execute(
                        select(cls)
                        .where(col(cls.user_id) == user_id, col(cls.bot_id) == bot_id)
                        .order_by(col(cls.id).asc())
                    )
                )
                .scalars()
                .all()
            )
            if user_rows and not any(row.is_main_id for row in user_rows):
                user_rows[0].is_main_id = True
                session.add(user_rows[0])

        remain = await session.execute(select(col(cls.id)).where(col(cls.steamid64) == steamid64).limit(1))
        if remain.scalars().first() is None:
            await session.execute(delete(SteamAuth).where(col(SteamAuth.steamid64) == steamid64))
        return deleted

    @classmethod
    async def migrate_from_legacy(
        cls: type[T_SteamUserBind],
        *,
        force: bool = False,
    ) -> LegacyBindMigrationResult:
        """从旧 steambind 表去重合并迁入新表；force 为真时忽略完成标记增量补迁。"""
        global _ready
        async with _get_ready_lock():
            await _ensure_tables()
            result = await cls._migrate_from_legacy_body(force=force)
            _ready = True
            return result

    @classmethod
    @with_session
    async def _migrate_from_legacy_body(
        cls: type[T_SteamUserBind],
        session: AsyncSession,
        *,
        force: bool = False,
    ) -> LegacyBindMigrationResult:
        marker = (
            (
                await session.execute(
                    select(SteamPoll).where(
                        col(SteamPoll.task_name) == _MIGRATION_TASK,
                        col(SteamPoll.key) == _MIGRATION_KEY,
                    )
                )
            )
            .scalars()
            .first()
        )
        if not force and marker is not None:
            return LegacyBindMigrationResult(
                skipped=True,
                has_legacy_table=False,
                migrated=0,
                merged=0,
                conflicts=0,
                existing=0,
            )

        conn = await session.connection()
        existing_columns = frozenset(await conn.run_sync(_legacy_columns))
        if not set(_LEGACY_BIND_COLUMNS) <= existing_columns:
            if marker is None:
                session.add(SteamPoll(task_name=_MIGRATION_TASK, key=_MIGRATION_KEY, value="done"))
            return LegacyBindMigrationResult(
                skipped=False,
                has_legacy_table=False,
                migrated=0,
                merged=0,
                conflicts=0,
                existing=0,
            )

        raw_result = await session.execute(text(f"SELECT * FROM {_LEGACY_TABLE} ORDER BY id ASC"))
        legacy_rows: list[_LegacyBindRow] = []
        for raw in raw_result.mappings():
            parsed = _to_legacy_bind_row(dict(raw), existing_columns)
            if parsed is not None:
                legacy_rows.append(parsed)

        candidates, merged, conflicts = _merge_legacy_rows(legacy_rows)
        by_user: dict[tuple[str, str], list[_MergedBindCandidate]] = {}
        for item in candidates:
            user_key = (item.user_id, item.bot_id)
            if user_key in by_user:
                by_user[user_key].append(item)
            else:
                by_user[user_key] = [item]

        existing_rows = list((await session.execute(select(cls))).scalars().all())
        existing_keys = {(row.bot_id, row.steamid64) for row in existing_rows}
        users_with_main = {(row.user_id, row.bot_id) for row in existing_rows if row.is_main_id}
        existing_by_user: dict[tuple[str, str], list[T_SteamUserBind]] = {}
        for row in existing_rows:
            user_key = (row.user_id, row.bot_id)
            if user_key in existing_by_user:
                existing_by_user[user_key].append(row)
            else:
                existing_by_user[user_key] = [row]

        migrated = 0
        existing_skipped = 0
        for user_key, items in by_user.items():
            ordered = sorted(items, key=lambda item: item.first_id)
            to_insert = [item for item in ordered if (item.bot_id, item.steamid64) not in existing_keys]
            existing_skipped += len(ordered) - len(to_insert)
            if not to_insert:
                continue

            prior_rows = existing_by_user[user_key] if user_key in existing_by_user else []
            user_groups = merge_groups(
                *(row.group_id for row in prior_rows),
                *(item.groups for item in ordered),
            )
            for row in prior_rows:
                if row.group_id != user_groups:
                    row.group_id = user_groups
                    session.add(row)

            main_sid: str | None
            if user_key in users_with_main:
                main_sid = None
            else:
                main_candidates = [item for item in to_insert if item.is_main_id]
                if main_candidates:
                    main_sid = max(main_candidates, key=lambda item: item.last_id).steamid64
                else:
                    main_sid = to_insert[0].steamid64

            for item in to_insert:
                session.add(
                    cls(
                        user_id=item.user_id,
                        bot_id=item.bot_id,
                        group_id=user_groups,
                        steamid64=item.steamid64,
                        is_main_id=item.steamid64 == main_sid,
                    )
                )
                existing_keys.add((item.bot_id, item.steamid64))
                migrated += 1
            if main_sid is not None:
                users_with_main.add(user_key)

        if marker is None:
            session.add(SteamPoll(task_name=_MIGRATION_TASK, key=_MIGRATION_KEY, value="done"))
        return LegacyBindMigrationResult(
            skipped=False,
            has_legacy_table=True,
            migrated=migrated,
            merged=merged,
            conflicts=conflicts,
            existing=existing_skipped,
        )

    @classmethod
    @with_session
    async def scan_legacy_push_rows(
        cls: type[T_SteamUserBind],
        session: AsyncSession,
    ) -> LegacyPushScan | None:
        """扫描 1.0 遗留推送开关；数据库异常时返回 None 交命令层提示。"""
        conn = await session.connection()
        existing = set(await conn.run_sync(_legacy_columns))
        if not set(_LEGACY_REQUIRED_COLUMNS) <= existing:
            return LegacyPushScan(has_legacy_columns=False, rows=[], skipped=0)

        ordered = (*_LEGACY_REQUIRED_COLUMNS, *_LEGACY_OPTIONAL_COLUMNS)
        columns = frozenset(name for name in ordered if name in existing)
        result = await session.execute(text(f"SELECT * FROM {_LEGACY_TABLE}"))
        rows: list[LegacyPushRow] = []
        skipped = 0
        for raw in result.mappings():
            row = _to_legacy_row(dict(raw), columns)
            if row is None:
                skipped += 1
            else:
                rows.append(row)
        return LegacyPushScan(has_legacy_columns=True, rows=rows, skipped=skipped)


@site.register_admin
class SteamUserBindAdmin(GsAdminModel):
    pk_name = "id"
    page_schema = PageSchema(label="Steam绑定管理", icon="fa fa-users")
    model = SteamUserBind
