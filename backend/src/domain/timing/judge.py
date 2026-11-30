"""按机芯最偏的修正均值验走时。

单台读数的测量区间为 ``[v−u, v+u]``，扣减该台台差区间 ``b`` 后得到这台
读数的修正区间 ``[v−u, v+u] − b``。同一机芯在多台都有读数时，对各台修正
区间逐端点取算术平均，得到机芯的修正均值区间——它的两个端点就是“最偏”
的两种可能修正均值。

判定语义严格对应题述：

* 修正区间被原限完全包含（所有可能值都在原限内）→ ``pass`` 合格；
* 修正区间整体高于上限或整体低于下限（全越限）→ ``fail`` 超限；
* 一端在内一端在外、与边界相切后仍有跨限可能、台差解不出或没有任何可用
  读数（台差解不出 / 判定不一）→ ``pending`` 待定。

边界相切不算越限：端点恰好落在原限上时，该端点仍“在原限内”。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from src.domain.timing.bias import BiasResult
from src.domain.timing.interval import Interval
from src.domain.timing.models import Limit, Reading


class MovementVerdict(StrEnum):
    PASS = "pass"          # 合格：所有可能值都在原限内
    FAIL = "fail"          # 超限：所有可能值都越限
    PENDING = "pending"    # 待定：跨限、台差解不出或判定不一


@dataclass(frozen=True)
class CorrectedReading:
    bench: str
    measured: Interval
    bias: Interval | None
    corrected: Interval | None  # None 表示该台台差解不出，读数无法参与判定


@dataclass(frozen=True)
class MovementResult:
    movement: str
    verdict: MovementVerdict
    limit: Limit
    corrected_mean: Interval | None
    used_benches: tuple[str, ...]
    blocked_benches: tuple[str, ...]
    readings: tuple[CorrectedReading, ...]
    reasons: tuple[str, ...] = field(default_factory=tuple)

    @property
    def decided(self) -> bool:
        return self.verdict in (MovementVerdict.PASS, MovementVerdict.FAIL)


def _average_intervals(intervals: list[Interval]) -> Interval:
    total_low = sum((item.low for item in intervals), Decimal(0))
    total_high = sum((item.high for item in intervals), Decimal(0))
    count = Decimal(len(intervals))
    return Interval(total_low / count, total_high / count)


def correct_reading(reading: Reading, bias: BiasResult) -> CorrectedReading:
    measured = Interval.from_uncertainty(reading.value, reading.tolerance)
    bench_bias = bias.interval_of(reading.bench)
    if bench_bias is None:
        return CorrectedReading(reading.bench, measured, None, None)
    return CorrectedReading(reading.bench, measured, bench_bias, measured - bench_bias)


def _classify(corrected_mean: Interval, limit: Limit) -> MovementVerdict:
    allowed = Interval(limit.lower, limit.upper)
    if allowed.contains(corrected_mean):
        return MovementVerdict.PASS
    if corrected_mean.strictly_above(allowed) or corrected_mean.strictly_below(allowed):
        return MovementVerdict.FAIL
    # 区间与原限部分相交但互不包含：可能值有的在限内、有的越限 → 判定不一。
    return MovementVerdict.PENDING


def judge_movement(movement: str, readings, bias: BiasResult, limit: Limit) -> MovementResult:
    """对单个机芯汇总其全部台架读数并给出三态判定。"""
    corrected = tuple(correct_reading(reading, bias) for reading in readings)
    usable = [item.corrected for item in corrected if item.corrected is not None]
    used = tuple(item.bench for item in corrected if item.corrected is not None)
    blocked = tuple(item.bench for item in corrected if item.corrected is None)

    if not usable:
        return MovementResult(
            movement=movement, verdict=MovementVerdict.PENDING, limit=limit,
            corrected_mean=None, used_benches=(), blocked_benches=blocked,
            readings=corrected,
            reasons=("no usable reading: every bench bias is undetermined",),
        )

    corrected_mean = _average_intervals(usable)
    if blocked:
        # 部分读数因台差待定无法纳入，可用与不可用并存本身就是判定不一。
        verdict = MovementVerdict.PENDING
        reasons = (f"bench bias undetermined for: {', '.join(blocked)}",)
    else:
        verdict = _classify(corrected_mean, limit)
        reasons = ()
    return MovementResult(
        movement=movement, verdict=verdict, limit=limit,
        corrected_mean=corrected_mean, used_benches=used,
        blocked_benches=blocked, readings=corrected, reasons=reasons,
    )


def judge_snapshot(readings, bias: BiasResult, limits) -> dict[str, MovementResult]:
    """对一批测值按机芯分组判定。

    ``limits`` 为 ``{机芯: Limit}``；未配置原限的机芯无法比较，按待定处理，
    避免在缺规则时给出虚假的合格/超限结论。
    """
    grouped: dict[str, list[Reading]] = {}
    for reading in readings:
        grouped.setdefault(reading.movement, []).append(reading)

    results: dict[str, MovementResult] = {}
    for movement, group in grouped.items():
        limit = limits.get(movement)
        if limit is None:
            results[movement] = MovementResult(
                movement=movement, verdict=MovementVerdict.PENDING,
                limit=Limit(0, 0), corrected_mean=None, used_benches=(),
                blocked_benches=tuple(sorted({reading.bench for reading in group})),
                readings=tuple(correct_reading(reading, bias) for reading in group),
                reasons=("no timing limit configured for movement",),
            )
            continue
        results[movement] = judge_movement(movement, group, bias, limit)
    return results
