"""换台/测值账本：版本化落账、更正留痕、签发快照与交接控制。

账本把所有输入视为只追加（append-only）的事实流：

* 换台记录与测值都按业务键保存完整版本链，更正只追加新版本并把当前指针
  前移，历史版本、更正理由与落账序号永久保留，可逐条回读。
* 签发（``sign``）对调用时刻**已落账**的当前测值与换台记录做一次完整
  判定，并把当时的台差区间、逐台修正值与判定结论固化成不可变快照；之后
  任何更正都不会改写老快照，满足“原签和当时的测值仍可回读”。
* 更正影响到的机芯（换台更正会牵连所有共用这些台的机芯；测值更正只牵连
  该机芯）其最近一次签发自动失效，进入改判暂停状态，交接单中剔除，直到
  按新数据重新签发；同批未受影响的机芯照常交接。

并发方面，账本用一把可重入锁把“更正 / 签发 / 交接”串行化：持锁期间读到
的当前版本集合即“当时已落账”的全部事实，更正与签发并发时签发要么在更
正落账前、要么在其后，不会读到半更新状态。真实部署把这层语义映射成数据库
事务与行锁即可，领域层不依赖具体数据库。
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Mapping

from src.domain.timing.bias import BiasResult, estimate_bias
from src.domain.timing.judge import MovementResult, MovementVerdict, judge_snapshot
from src.domain.timing.models import Limit, Reading, Transfer

TransferKey = tuple[str, str, str]
ReadingKey = tuple[str, str]


class LedgerError(ValueError):
    """账本操作的领域级异常（重复更正、未签发即交接等）。"""


@dataclass(frozen=True)
class TransferHistory:
    key: TransferKey
    versions: tuple[Transfer, ...]
    sequence: tuple[int, ...]
    reasons: tuple[str, ...]

    @property
    def current(self) -> Transfer:
        return self.versions[-1]

    @property
    def revision(self) -> int:
        return len(self.versions)


@dataclass(frozen=True)
class ReadingHistory:
    key: ReadingKey
    versions: tuple[Reading, ...]
    sequence: tuple[int, ...]
    reasons: tuple[str, ...]

    @property
    def current(self) -> Reading:
        return self.versions[-1]

    @property
    def revision(self) -> int:
        return len(self.versions)


@dataclass(frozen=True)
class SignedResult:
    """一次签发的不可变快照。"""

    movement: str
    version: int
    verdict: MovementVerdict
    limit: Limit
    result: MovementResult
    bias: Mapping[str, tuple]  # bench -> (low, high) 十进制端点，便于序列化
    reading_revisions: Mapping[ReadingKey, int]
    transfer_revisions: Mapping[TransferKey, int]
    sequence: int
    superseded: bool

    @property
    def effective(self) -> bool:
        """未被后续更正失效、且未被重签取代的签发才对交接有效。"""
        return not self.superseded


@dataclass(frozen=True)
class Handoff:
    batch: str
    passed: tuple[SignedResult, ...]
    failed: tuple[SignedResult, ...]
    pending: tuple[SignedResult, ...]
    paused: tuple[str, ...]       # 改判暂停、等待重签的机芯
    unsigned: tuple[str, ...]     # 尚未签发的机芯

    @property
    def releasable(self) -> tuple[SignedResult, ...]:
        """可照常交接的合格件；暂停件与未签发件不在其中。"""
        return self.passed


def _bias_to_plain(bias: BiasResult) -> dict[str, tuple[Decimal, Decimal]]:
    return {bench: (interval.low, interval.high) for bench, interval in bias.intervals.items()}


class Ledger:
    """线程安全的检定台走时账本。"""

    def __init__(self, reference_bench: str, limits: Mapping[str, Limit] | None = None):
        self._reference = reference_bench
        self._limits: dict[str, Limit] = dict(limits or {})
        self._transfers: dict[TransferKey, TransferHistory] = {}
        self._readings: dict[ReadingKey, ReadingHistory] = {}
        self._signatures: dict[str, list[SignedResult]] = {}
        self._seq = 0
        self._lock = threading.RLock()

    # ---- 基础工具 -----------------------------------------------------

    def _next_sequence(self) -> int:
        self._seq += 1
        return self._seq

    def set_limit(self, movement: str, limit: Limit) -> None:
        with self._lock:
            self._limits[movement] = limit

    @property
    def reference_bench(self) -> str:
        return self._reference

    # ---- 换台记录 -----------------------------------------------------

    def post_transfer(self, transfer: Transfer, reason: str = "initial posting") -> TransferHistory:
        """登记一条换台记录；同键再次登记必须走 ``correct_transfer``。"""
        with self._lock:
            key = (transfer.movement, transfer.source_bench, transfer.target_bench)
            if key in self._transfers:
                raise LedgerError(
                    f"transfer {key} already posted; use correct_transfer to revise it"
                )
            history = TransferHistory(
                key=key, versions=(transfer,),
                sequence=(self._next_sequence(),), reasons=(reason,),
            )
            self._transfers[key] = history
            # 迟到的换台记录同样是新事实：连通台上已签发的机芯一律暂停待重签，
            # 原签仍保留在版本链中可回读。
            self._invalidate(self._movements_on_benches({transfer.source_bench, transfer.target_bench}))
            return history

    def correct_transfer(self, transfer: Transfer, reason: str) -> TransferHistory:
        """追加换台记录的更正版本，并失效受牵连机芯的现有签发。

        台差是按整张换台约束网解出的，任何一条边变化都可能改变所有连通台
        的台差区间，因此在这两台上有读数的机芯全部进入改判暂停。
        """
        with self._lock:
            key = (transfer.movement, transfer.source_bench, transfer.target_bench)
            history = self._transfers.get(key)
            if history is None:
                raise LedgerError(f"transfer {key} does not exist; post it before correcting")
            if not reason or not reason.strip():
                raise LedgerError("a correction reason is required for audit traceability")
            history = TransferHistory(
                key=key,
                versions=history.versions + (transfer,),
                sequence=history.sequence + (self._next_sequence(),),
                reasons=history.reasons + (reason,),
            )
            self._transfers[key] = history
            affected = self._movements_on_benches({transfer.source_bench, transfer.target_bench})
            self._invalidate(affected)
            return history

    def transfer_history(self, key: TransferKey) -> TransferHistory:
        with self._lock:
            try:
                return self._transfers[key]
            except KeyError:
                raise LedgerError(f"transfer {key} not found") from None

    def current_transfers(self) -> tuple[Transfer, ...]:
        with self._lock:
            return tuple(history.current for history in self._transfers.values())

    # ---- 走时测值 -----------------------------------------------------

    def post_reading(self, reading: Reading, reason: str = "initial posting") -> ReadingHistory:
        with self._lock:
            key = (reading.movement, reading.bench)
            if key in self._readings:
                raise LedgerError(
                    f"reading {key} already posted; use correct_reading to revise it"
                )
            history = ReadingHistory(
                key=key, versions=(reading,),
                sequence=(self._next_sequence(),), reasons=(reason,),
            )
            self._readings[key] = history
            # 迟到读数属于新事实：若该机芯已有有效签发，先暂停待重签。
            self._invalidate({reading.movement})
            return history

    def correct_reading(self, reading: Reading, reason: str) -> ReadingHistory:
        """追加某机芯某台测值的更正版本，仅失效该机芯的现有签发。"""
        with self._lock:
            key = (reading.movement, reading.bench)
            history = self._readings.get(key)
            if history is None:
                raise LedgerError(f"reading {key} does not exist; post it before correcting")
            if not reason or not reason.strip():
                raise LedgerError("a correction reason is required for audit traceability")
            history = ReadingHistory(
                key=key,
                versions=history.versions + (reading,),
                sequence=history.sequence + (self._next_sequence(),),
                reasons=history.reasons + (reason,),
            )
            self._readings[key] = history
            self._invalidate({reading.movement})
            return history

    def reading_history(self, key: ReadingKey) -> ReadingHistory:
        with self._lock:
            try:
                return self._readings[key]
            except KeyError:
                raise LedgerError(f"reading {key} not found") from None

    def current_readings(self) -> tuple[Reading, ...]:
        with self._lock:
            return tuple(history.current for history in self._readings.values())

    # ---- 签发 ---------------------------------------------------------

    def _evaluate(self) -> tuple[BiasResult, dict[str, MovementResult]]:
        bias = estimate_bias(self.current_transfers(), self._reference)
        results = judge_snapshot(self.current_readings(), bias, self._limits)
        return bias, results

    def sign(self, movement: str) -> SignedResult:
        """按调用时刻已落账的测值与换台记录签发一个机芯。

        重签会生成新版本快照并把旧快照标记为 superseded；老快照仍可通过
        ``signature_history`` 完整回读。
        """
        with self._lock:
            bias, results = self._evaluate()
            result = results.get(movement)
            if result is None:
                raise LedgerError(f"movement {movement} has no posted reading to sign")
            prior = self._signatures.setdefault(movement, [])
            if prior and prior[-1].effective:
                # 有效签发不得被静默覆盖：先有更正使其失效，才能重签。
                raise LedgerError(
                    f"movement {movement} already has an effective signature; "
                    "a correction must invalidate it before re-signing"
                )
            version = len(prior) + 1
            reading_revisions = {
                history.key: history.revision
                for history in self._readings.values() if history.key[0] == movement
            }
            transfer_revisions = {
                history.key: history.revision for history in self._transfers.values()
            }
            signed = SignedResult(
                movement=movement, version=version, verdict=result.verdict,
                limit=result.limit, result=result, bias=_bias_to_plain(bias),
                reading_revisions=reading_revisions,
                transfer_revisions=transfer_revisions,
                sequence=self._next_sequence(), superseded=False,
            )
            prior.append(signed)
            return signed

    def signature(self, movement: str) -> SignedResult:
        """读取机芯当前（最新一次）签发快照；未签发时报错。"""
        with self._lock:
            history = self._signatures.get(movement)
            if not history:
                raise LedgerError(f"movement {movement} has never been signed")
            return history[-1]

    def signature_history(self, movement: str) -> tuple[SignedResult, ...]:
        with self._lock:
            history = self._signatures.get(movement)
            if not history:
                raise LedgerError(f"movement {movement} has never been signed")
            return tuple(history)

    def is_paused(self, movement: str) -> bool:
        """改判暂停：签发被更正失效、且尚未完成重签。"""
        with self._lock:
            history = self._signatures.get(movement)
            if not history:
                return False
            return bool(history[-1].superseded)

    # ---- 交接 ---------------------------------------------------------

    def handoff(self, batch: str, movements) -> Handoff:
        """生成一批机芯的交接单。

        改判暂停件一律剔除（列入 ``paused``），从未签发的列入 ``unsigned``，
        其余按最新有效签发的判定分桶；同批未改判件不受影响、照常交接。
        """
        with self._lock:
            passed, failed, pending, paused, unsigned = [], [], [], [], []
            for movement in movements:
                history = self._signatures.get(movement)
                if not history:
                    unsigned.append(movement)
                    continue
                latest = history[-1]
                if latest.superseded:
                    paused.append(movement)
                    continue
                if latest.verdict == MovementVerdict.PASS:
                    passed.append(latest)
                elif latest.verdict == MovementVerdict.FAIL:
                    failed.append(latest)
                else:
                    pending.append(latest)
            order = lambda items: tuple(sorted(items, key=lambda item: item.movement))
            return Handoff(
                batch=batch, passed=order(passed), failed=order(failed),
                pending=order(pending),
                paused=tuple(sorted(paused)), unsigned=tuple(sorted(unsigned)),
            )

    # ---- 内部辅助 -----------------------------------------------------

    def _movements_on_benches(self, benches) -> set[str]:
        bench_set = set(benches)
        return {
            history.key[0]
            for history in self._readings.values()
            if history.key[1] in bench_set
        }

    def _invalidate(self, movements) -> None:
        for movement in movements:
            history = self._signatures.get(movement)
            if not history:
                continue
            latest = history[-1]
            if not latest.superseded:
                history[-1] = SignedResult(
                    movement=latest.movement, version=latest.version,
                    verdict=latest.verdict, limit=latest.limit, result=latest.result,
                    bias=latest.bias, reading_revisions=latest.reading_revisions,
                    transfer_revisions=latest.transfer_revisions,
                    sequence=latest.sequence, superseded=True,
                )

    def facts_as_of(self, sequence: int):
        """回放截至某落账序号的事实视图。

        对每条版本链取落账序号不晚于 ``sequence`` 的最新版本。用于核验签发
        快照确实只依赖签发当时已落账的数据：用该视图重算应与快照一致。
        """
        transfers, readings = [], []
        for history in self._transfers.values():
            current = None
            for version, seq in zip(history.versions, history.sequence):
                if seq <= sequence:
                    current = version
            if current is not None:
                transfers.append(current)
        for history in self._readings.values():
            current = None
            for version, seq in zip(history.versions, history.sequence):
                if seq <= sequence:
                    current = version
            if current is not None:
                readings.append(current)
        return tuple(transfers), tuple(readings)

    def current_state(self) -> dict:
        """调试/审计用：导出当前全部版本指针与暂停状态。"""
        with self._lock:
            return {
                "reference_bench": self._reference,
                "transfers": {str(key): history.revision for key, history in self._transfers.items()},
                "readings": {str(key): history.revision for key, history in self._readings.items()},
                "signed": {
                    movement: {"version": history[-1].version, "effective": history[-1].effective}
                    for movement, history in self._signatures.items()
                },
                "paused": sorted(movement for movement in self._signatures if self.is_paused(movement)),
            }
