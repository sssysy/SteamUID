"""Steam API 与缓存模型的公共 Pydantic v2 基类。"""

from typing import TypeVar

from pydantic import BaseModel, ConfigDict, TypeAdapter

_T = TypeVar("_T")


class SteamModel(BaseModel):
    """外部响应与持久化缓存统一基类：忽略未知字段并支持别名与属性名双入口。"""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)


def validate_json_type(target_type: type[_T], raw: bytes | str) -> _T:
    """用 TypeAdapter 校验顶层为 dict / list 的 JSON 载荷。"""
    return TypeAdapter(target_type).validate_json(raw)


def dump_json_type(target_type: type[_T], value: _T, *, by_alias: bool = True) -> str:
    """用 TypeAdapter 把顶层为 dict / list 的模型集合编码为 UTF-8 JSON 文本。"""
    return TypeAdapter(target_type).dump_json(value, by_alias=by_alias).decode("utf-8")
