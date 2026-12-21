import json
import struct
from typing import Any

from sqlalchemy import func
from sqlalchemy.types import UserDefinedType


def parse_vector(value: str | bytes | bytearray | memoryview | list[float]) -> list[float]:
    """Decode a MySQL VECTOR value returned as text, binary, or a list."""
    if isinstance(value, list):
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        if len(raw) % 4 == 0:
            return list(struct.unpack(f"<{len(raw) // 4}f", raw))
        value = raw.decode("utf-8")
    parsed = json.loads(value)
    if not isinstance(parsed, list):
        raise ValueError("Invalid VECTOR value.")
    return [float(item) for item in parsed]


class Vector(UserDefinedType[list[float]]):
    """MySQL 9 VECTOR column bound and read through STRING_TO_VECTOR/VECTOR_TO_STRING."""

    cache_ok = True

    def __init__(self, dimensions: int) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **kw: object) -> str:
        return f"VECTOR({self.dimensions})"

    def bind_processor(self, dialect: Any) -> Any:
        def process(value: list[float] | str | None) -> str | None:
            if value is None:
                return None
            if isinstance(value, str):
                return value
            values = [float(item) for item in value]
            if len(values) != self.dimensions:
                raise ValueError(f"Expected {self.dimensions} dimensions, got {len(values)}.")
            return "[" + ",".join(repr(item) for item in values) + "]"

        return process

    def bind_expression(self, bindvalue: Any) -> Any:
        return func.STRING_TO_VECTOR(bindvalue)

    def column_expression(self, colexpr: Any) -> Any:
        return func.VECTOR_TO_STRING(colexpr)

    def result_processor(self, dialect: Any, coltype: Any) -> Any:
        def process(value: object) -> list[float] | None:
            if value is None:
                return None
            return parse_vector(value)  # type: ignore[arg-type]

        return process
