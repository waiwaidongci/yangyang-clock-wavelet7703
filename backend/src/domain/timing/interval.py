"""闭区间运算。

台差与测值都带误差上限，单个数值天然对应一个闭区间。判定只依赖区间端点，
因此这里集中实现加减、取负与包含/越限比较，避免在业务代码里散落端点公式。

内部统一使用 ``decimal.Decimal``：题述规则涉及大量边界比较（“在原限内”
“全越限”），二进制浮点的舍入可能让恰好在边界上的值误判，十进制精确运算
可以让边界语义稳定可解释。输入接受 int/float/str/Decimal，浮点先经
``str()`` 转成十进制字面值，不做二进制层面的隐式近似。
"""
from __future__ import annotations

from decimal import Decimal
from typing import Union

Number = Union[int, float, str, Decimal]


def as_decimal(value: Number) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):  # bool 是 int 的子类，但语义上不是测量值
        raise TypeError("boolean is not a valid measurement number")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    parsed = Decimal(value)
    if not parsed.is_finite():
        raise ValueError("interval bounds must be finite")
    return parsed


class Interval:
    """闭区间 ``[low, high]``，要求 ``low <= high``。"""

    __slots__ = ("low", "high")

    def __init__(self, low: Number, high: Number):
        self.low = as_decimal(low)
        self.high = as_decimal(high)
        if self.low > self.high:
            raise ValueError(f"interval lower bound {self.low} exceeds upper bound {self.high}")

    @classmethod
    def point(cls, value: Number) -> "Interval":
        center = as_decimal(value)
        return cls(center, center)

    @classmethod
    def from_uncertainty(cls, center: Number, half_width: Number) -> "Interval":
        center = as_decimal(center)
        half_width = as_decimal(half_width)
        if half_width < 0:
            raise ValueError("uncertainty half-width must be non-negative")
        return cls(center - half_width, center + half_width)

    def __add__(self, other: "Interval") -> "Interval":
        return Interval(self.low + other.low, self.high + other.high)

    def __sub__(self, other: "Interval") -> "Interval":
        # [a,b] - [c,d] = [a-d, b-c]
        return Interval(self.low - other.high, self.high - other.low)

    def __neg__(self) -> "Interval":
        return Interval(-self.high, -self.low)

    def scale(self, factor: Number) -> "Interval":
        factor = as_decimal(factor)
        if factor >= 0:
            return Interval(self.low * factor, self.high * factor)
        return Interval(self.high * factor, self.low * factor)

    @property
    def width(self) -> Decimal:
        return self.high - self.low

    def contains(self, other: "Interval") -> bool:
        """``other`` 的所有可能值都落在本区间内（边界相切算包含）。"""
        return self.low <= other.low and other.high <= self.high

    def strictly_above(self, other: "Interval") -> bool:
        """本区间整体高于 ``other`` 的上界（相切不算越限）。"""
        return self.low > other.high

    def strictly_below(self, other: "Interval") -> bool:
        """本区间整体低于 ``other`` 的下界（相切不算越限）。"""
        return self.high < other.low

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Interval) and self.low == other.low and self.high == other.high

    def __hash__(self) -> int:
        return hash((self.low, self.high))

    def __repr__(self) -> str:
        return f"Interval({self.low!r}, {self.high!r})"
