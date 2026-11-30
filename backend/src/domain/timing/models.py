"""走时判定的输入数据结构。

* ``Transfer``：同一机芯在两台之间换台测得的均值差与误差上限。
* ``Reading``：某机芯在某检定台上的走时测值与误差上限。
* ``Limit``：机芯走时的原始上下限（秒/日等单位由调用方统一即可）。

字段保持普通 dataclass，数值在内部转 ``Decimal``，不绑定任何 Web/ORM 框架，
方便在服务层、批处理脚本与测试中复用。
"""
from __future__ import annotations

from dataclasses import dataclass

from src.domain.timing.interval import Number, as_decimal


@dataclass(frozen=True)
class Transfer:
    """同一机芯在 ``source_bench`` 与 ``target_bench`` 间的换台观测。

    ``mean_diff`` 约定为「目标台均值 − 源台均值」。例如机芯在 A 台均值为
    1.0、在 B 台均值为 1.6，则 A→B 的均值差为 +0.6。误差上限 ``tolerance``
    将该差值约束为闭区间 ``[mean_diff - tolerance, mean_diff + tolerance]``。
    """

    movement: str
    source_bench: str
    target_bench: str
    mean_diff: Number
    tolerance: Number

    def __post_init__(self) -> None:
        diff = as_decimal(self.mean_diff)
        tol = as_decimal(self.tolerance)
        if tol < 0:
            raise ValueError("transfer tolerance must be non-negative")
        if self.source_bench == self.target_bench:
            raise ValueError("a transfer must connect two different benches")
        # dataclass(frozen=True) 下通过 object.__setattr__ 写入规范化结果。
        object.__setattr__(self, "mean_diff", diff)
        object.__setattr__(self, "tolerance", tol)


@dataclass(frozen=True)
class Reading:
    """机芯在某检定台上的一次走时测量。

    测值本身带误差上限 ``tolerance``，对应测量区间
    ``[value - tolerance, value + tolerance]``。同一机芯可在多台各有读数，
    判定时逐台扣减台差后再合并。
    """

    movement: str
    bench: str
    value: Number
    tolerance: Number

    def __post_init__(self) -> None:
        value = as_decimal(self.value)
        tol = as_decimal(self.tolerance)
        if tol < 0:
            raise ValueError("reading tolerance must be non-negative")
        object.__setattr__(self, "value", value)
        object.__setattr__(self, "tolerance", tol)


@dataclass(frozen=True)
class Limit:
    """走时原限，闭区间 ``[lower, upper]``，边界相切仍算在限内。"""

    lower: Number
    upper: Number

    def __post_init__(self) -> None:
        lower = as_decimal(self.lower)
        upper = as_decimal(self.upper)
        if lower > upper:
            raise ValueError("limit lower bound must not exceed upper bound")
        object.__setattr__(self, "lower", lower)
        object.__setattr__(self, "upper", upper)
