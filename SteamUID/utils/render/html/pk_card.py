"""多人游戏时长 PK 卡片：动态列宽、总时长、共有游戏 PK 与个人最长榜。"""

import html
from dataclasses import dataclass

from .render import read_styles, render_html, get_template
from .card_footer import footer_html
from .account_pill import PillAccount, pill_html
from ...helper.ranking import format_duration

_CARD_PAD_X = 28
_LEFT_COL_WIDTH = 280
_PLAYER_COL_WIDTH = 220
_COL_GAP = 12

_HEADER_HEIGHT = 120
_TOTAL_HEIGHT = 96
_SECTION_BAR_HEIGHT = 40
_ROW_HEIGHT = 48
_FOOTER_HEIGHT = 56


@dataclass(frozen=True)
class PkPlayer:
    """PK 卡片中的一名玩家资料与总时长统计。"""

    account: PillAccount
    is_public: bool
    total_minutes: int
    played_count: int
    is_total_winner: bool


@dataclass(frozen=True)
class PkCommonRow:
    """共有游戏 PK 的一行数据；minutes_by_player 中 None 表示未公开。"""

    appid: str
    name: str
    cover_url: str
    minutes_by_player: tuple[int | None, ...]


@dataclass(frozen=True)
class PkLongestItem:
    """玩家个人最长游玩榜的单款游戏条目。"""

    appid: str
    name: str
    cover_url: str
    playtime_minutes: int


@dataclass(frozen=True)
class PkCard:
    """整张时长 PK 卡片的渲染数据。"""

    title: str
    players: tuple[PkPlayer, ...]
    common_total_count: int
    common_rows: tuple[PkCommonRow, ...]
    longest_by_player: tuple[tuple[PkLongestItem, ...], ...]
    longest_limit: int
    card_bg_url: str


def canvas_width_of(player_count: int) -> int:
    """按参赛人数动态计算画布总宽度，每多一人增加一列宽度与列间距。"""
    return _CARD_PAD_X * 2 + _LEFT_COL_WIDTH + player_count * _PLAYER_COL_WIDTH + player_count * _COL_GAP


def _pill_wrap_html(player: PkPlayer) -> str:
    cls = "pk-pill-wrap is-winner" if player.is_total_winner else "pk-pill-wrap"
    return f'<div class="{cls}">{pill_html(player.account)}</div>'


def _total_cell_html(player: PkPlayer, max_total_minutes: int) -> str:
    if not player.is_public:
        return (
            '<div class="total-cell">'
            '<div class="total-hours muted-dash">未公开</div>'
            '<div class="total-games">游戏库未公开</div>'
            '<div class="total-bar-wrap"><div class="total-bar-fill" style="width: 0%;"></div></div>'
            "</div>"
        )

    hours_cls = "total-hours win-gold" if player.is_total_winner else "total-hours"
    fill_cls = "total-bar-fill is-winner" if player.is_total_winner else "total-bar-fill"
    pct = (player.total_minutes / max_total_minutes * 100.0) if max_total_minutes > 0 else 0.0
    duration_text = format_duration(player.total_minutes * 60)
    return (
        '<div class="total-cell">'
        f'<div class="{hours_cls}">{duration_text}</div>'
        f'<div class="total-games">{player.played_count} 款已游玩</div>'
        f'<div class="total-bar-wrap"><div class="{fill_cls}" style="width: {pct:.1f}%;"></div></div>'
        "</div>"
    )


def _common_cell_html(minutes: int | None, best_minutes: int, has_unique_winner: bool) -> str:
    if minutes is None:
        return '<div class="common-cell muted-dash">-</div>'
    is_win = has_unique_winner and minutes == best_minutes
    cls = "common-cell win-gold" if is_win else "common-cell"
    return f'<div class="{cls}">{format_duration(minutes * 60)}</div>'


def _common_row_html(row: PkCommonRow) -> str:
    public_values = [m for m in row.minutes_by_player if m is not None]
    best = max(public_values) if public_values else 0
    has_unique_winner = bool(public_values) and best > 0 and public_values.count(best) == 1

    cover_html = ""
    if row.cover_url:
        cover_html = f'<img class="thumb" src="{html.escape(row.cover_url)}" alt="">'
    name = html.escape(row.name)
    cells_html = "\n".join(_common_cell_html(minutes, best, has_unique_winner) for minutes in row.minutes_by_player)
    return (
        '<div class="pk-grid-row common-row">'
        '<div class="item-main">'
        f'<div class="thumb-box">{cover_html}</div>'
        f'<div class="item-name" title="{name}">{name}</div>'
        "</div>"
        f"{cells_html}"
        "</div>"
    )


def _longest_cell_html(player: PkPlayer, item: PkLongestItem | None) -> str:
    if not player.is_public or item is None:
        return '<div class="longest-cell is-dash muted-dash">-</div>'

    cover_html = ""
    if item.cover_url:
        cover_html = f'<img class="thumb" src="{html.escape(item.cover_url)}" alt="">'
    name = html.escape(item.name)
    duration_text = format_duration(item.playtime_minutes * 60)
    return (
        '<div class="longest-cell">'
        f'<div class="longest-thumb">{cover_html}</div>'
        '<div class="longest-meta">'
        f'<div class="longest-name" title="{name}">{name}</div>'
        f'<div class="longest-time">{duration_text}</div>'
        "</div>"
        "</div>"
    )


def _longest_row_html(
    rank: int,
    players: tuple[PkPlayer, ...],
    longest_by_player: tuple[tuple[PkLongestItem, ...], ...],
) -> str:
    cells: list[str] = []
    for player, items in zip(players, longest_by_player):
        item = items[rank - 1] if rank - 1 < len(items) else None
        cells.append(_longest_cell_html(player, item))
    return (
        '<div class="pk-grid-row longest-row">'
        f'<div class="longest-rank-label"><span class="rank-num">#{rank}</span></div>'
        f"{''.join(cells)}"
        "</div>"
    )


def render_pk_card_html(card: PkCard) -> str:
    """拼装多人游戏时长 PK 卡片 HTML。"""
    player_count = len(card.players)
    canvas_width = canvas_width_of(player_count)
    public_totals = [p.total_minutes for p in card.players if p.is_public]
    max_total_minutes = max(public_totals) if public_totals else 0

    pills_html = "\n".join(_pill_wrap_html(player) for player in card.players)
    total_cells_html = "\n".join(_total_cell_html(player, max_total_minutes) for player in card.players)

    if card.common_rows:
        common_hint = (
            f"共 {card.common_total_count} 款 · 展示 Top {len(card.common_rows)}"
            if card.common_total_count > len(card.common_rows)
            else f"共 {card.common_total_count} 款"
        )
        common_rows_html = "\n".join(_common_row_html(row) for row in card.common_rows)
    else:
        common_hint = "共 0 款"
        common_rows_html = '<div class="section-empty">暂无公开玩家均游玩 ≥ 10 分钟的共有游戏</div>'

    longest_rows_count = max((len(items) for items in card.longest_by_player), default=0)
    if longest_rows_count > 0:
        longest_rows_html = "\n".join(
            _longest_row_html(rank, card.players, card.longest_by_player) for rank in range(1, longest_rows_count + 1)
        )
    else:
        longest_rows_html = '<div class="section-empty">暂无已游玩游戏数据</div>'

    template = get_template("steam_pk.html")
    return template.render(
        styles=read_styles("common.css", "pk.css"),
        canvas_width=canvas_width,
        card_pad_x=_CARD_PAD_X,
        left_col_width=_LEFT_COL_WIDTH,
        player_col_width=_PLAYER_COL_WIDTH,
        col_gap=_COL_GAP,
        player_count=player_count,
        bg_url=card.card_bg_url,
        title=html.escape(card.title),
        pills_html=pills_html,
        total_cells_html=total_cells_html,
        common_hint=html.escape(common_hint),
        common_rows_html=common_rows_html,
        longest_hint=f"Top {card.longest_limit}",
        longest_rows_html=longest_rows_html,
        footer_html=footer_html(),
    )


async def render_pk_card(card: PkCard) -> bytes:
    """将多人时长 PK 卡片渲染为 JPEG 字节。"""
    canvas_width = canvas_width_of(len(card.players))
    common_count = max(1, len(card.common_rows))
    longest_count = max(1, max((len(items) for items in card.longest_by_player), default=0))
    viewport_height = (
        _HEADER_HEIGHT
        + _TOTAL_HEIGHT
        + _SECTION_BAR_HEIGHT * 2
        + (common_count + longest_count) * _ROW_HEIGHT
        + _FOOTER_HEIGHT
    )
    return await render_html(
        render_pk_card_html(card),
        "#steam-pk-card",
        viewport_width=canvas_width + 40,
        viewport_height=max(viewport_height, 360),
        device_scale_factor=2.0,
    )
