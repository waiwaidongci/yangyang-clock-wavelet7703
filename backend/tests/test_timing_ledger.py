"""账本版本化、改判暂停、交接与并发语义的单元测试。"""
import random
import threading
import unittest
from decimal import Decimal

from src.domain.timing.bias import estimate_bias
from src.domain.timing.interval import Interval
from src.domain.timing.judge import MovementVerdict, judge_snapshot
from src.domain.timing.ledger import Ledger, LedgerError
from src.domain.timing.models import Limit, Reading, Transfer


def build_ledger():
    ledger = Ledger(reference_bench="REF", limits={"M1": Limit(-5, 5), "M2": Limit(-5, 5)})
    # REF -> A：b_A ∈ [0.9, 1.1]
    ledger.post_transfer(Transfer("M1", "REF", "A", "1.0", "0.1"))
    return ledger


class VersioningAndReadbackTests(unittest.TestCase):
    def test_reading_correction_keeps_full_history(self):
        ledger = build_ledger()
        ledger.post_reading(Reading("M1", "A", 2, 0))
        history = ledger.correct_reading(Reading("M1", "A", 9, 0), "recording sheet misread")
        self.assertEqual(history.revision, 2)
        self.assertEqual(history.versions[0].value, Decimal(2))
        self.assertEqual(history.current.value, Decimal(9))
        self.assertEqual(history.reasons, ("initial posting", "recording sheet misread"))
        self.assertEqual(len(history.sequence), 2)
        self.assertLess(history.sequence[0], history.sequence[1])

    def test_duplicate_post_must_use_correction(self):
        ledger = build_ledger()
        ledger.post_reading(Reading("M1", "A", 2, 0))
        with self.assertRaises(LedgerError):
            ledger.post_reading(Reading("M1", "A", 3, 0))
        with self.assertRaises(LedgerError):
            ledger.correct_reading(Reading("M1", "A", 3, 0), "   ")

    def test_correcting_unknown_fact_is_rejected(self):
        ledger = build_ledger()
        with self.assertRaises(LedgerError):
            ledger.correct_reading(Reading("M9", "A", 3, 0), "nope")
        with self.assertRaises(LedgerError):
            ledger.correct_transfer(Transfer("M9", "REF", "A", 1, 0), "nope")

    def test_transfer_history_readback(self):
        ledger = build_ledger()
        key = ("M1", "REF", "A")
        ledger.correct_transfer(Transfer("M1", "REF", "A", "1.2", "0.1"), "bench recalibration")
        history = ledger.transfer_history(key)
        self.assertEqual(history.versions[0].mean_diff, Decimal("1.0"))
        self.assertEqual(history.current.mean_diff, Decimal("1.2"))


class SignatureAndRejudgeTests(unittest.TestCase):
    def test_sign_uses_only_posted_values_at_that_time(self):
        ledger = build_ledger()
        ledger.post_reading(Reading("M1", "A", 2, 0))  # 修正 [0.9,1.1]，合格
        first = ledger.sign("M1")
        self.assertEqual(first.verdict, MovementVerdict.PASS)
        self.assertEqual(first.version, 1)
        self.assertTrue(first.effective)

    def test_late_correction_pauses_and_original_signature_remains_readable(self):
        ledger = build_ledger()
        ledger.post_reading(Reading("M1", "A", 2, 0))
        first = ledger.sign("M1")

        # 晚到的更正把测值改成越限。
        ledger.correct_reading(Reading("M1", "A", 9, 0), "late correction from night shift")
        self.assertTrue(ledger.is_paused("M1"))

        history = ledger.signature_history("M1")
        self.assertEqual(len(history), 1)
        self.assertTrue(history[0].superseded)          # 原签标记失效
        self.assertEqual(history[0].verdict, MovementVerdict.PASS)  # 原判定仍可回读
        self.assertEqual(history[0].sequence, first.sequence)

        # 重签按新判定办理。
        second = ledger.sign("M1")
        self.assertEqual(second.version, 2)
        self.assertEqual(second.verdict, MovementVerdict.FAIL)
        self.assertTrue(second.effective)
        self.assertFalse(ledger.is_paused("M1"))
        # 快照记录的读数版本指针已推进到修订版。
        self.assertEqual(second.reading_revisions[("M1", "A")], 2)

    def test_effective_signature_cannot_be_silently_overwritten(self):
        ledger = build_ledger()
        ledger.post_reading(Reading("M1", "A", 2, 0))
        ledger.sign("M1")
        with self.assertRaises(LedgerError):
            ledger.sign("M1")

    def test_sign_without_reading_is_rejected(self):
        ledger = build_ledger()
        with self.assertRaises(LedgerError):
            ledger.sign("M9")

    def test_transfer_correction_pauses_connected_movements_only(self):
        ledger = build_ledger()
        ledger.post_reading(Reading("M1", "A", 2, 0))
        ledger.post_reading(Reading("M2", "A", 1, 0))
        ledger.sign("M1")
        ledger.sign("M2")

        ledger.correct_transfer(Transfer("M1", "REF", "A", "4.0", "0.1"), "bench bias re-survey")
        self.assertTrue(ledger.is_paused("M1"))
        self.assertTrue(ledger.is_paused("M2"))

        # 重签后两台都按新台差判定：b_A ∈ [3.9,4.1]
        m1 = ledger.sign("M1")   # 修正 [2-4.1, 2-3.9] = [-2.1,-1.9]，仍合格
        m2 = ledger.sign("M2")   # 修正 [-3.1,-2.9]，仍合格
        self.assertEqual(m1.verdict, MovementVerdict.PASS)
        self.assertEqual(m2.verdict, MovementVerdict.PASS)

    def test_late_new_reading_pauses_existing_signature(self):
        ledger = build_ledger()
        ledger.post_reading(Reading("M1", "A", 2, 0))
        ledger.sign("M1")
        # 迟到的额外读数（新台位）也是新事实。
        ledger.post_reading(Reading("M1", "REF", 9, 0))
        self.assertTrue(ledger.is_paused("M1"))
        re_signed = ledger.sign("M1")
        self.assertEqual(set(re_signed.result.used_benches), {"A", "REF"})


class HandoffTests(unittest.TestCase):
    def test_paused_item_excluded_while_batchmates_continue(self):
        ledger = build_ledger()
        ledger.post_reading(Reading("M1", "A", 2, 0))   # 合格
        ledger.post_reading(Reading("M2", "A", 1, 0))   # 合格
        ledger.sign("M1")
        ledger.sign("M2")

        # M1 改判暂停，M2 未受影响照常交接。
        ledger.correct_reading(Reading("M1", "A", 9, 0), "late correction")
        handoff = ledger.handoff("batch-2026-11-30", ["M1", "M2"])
        self.assertEqual(handoff.paused, ("M1",))
        self.assertEqual([item.movement for item in handoff.releasable], ["M2"])
        self.assertEqual(handoff.unsigned, ())

    def test_handoff_buckets_verdicts_and_flags_unsigned(self):
        ledger = Ledger(reference_bench="REF",
                        limits={"P": Limit(-5, 5), "F": Limit(-5, 5), "U": Limit(-5, 5)})
        ledger.post_transfer(Transfer("P", "REF", "A", 0, 0))
        ledger.post_reading(Reading("P", "A", 1, 0))    # 合格
        ledger.post_reading(Reading("F", "A", 99, 0))   # 超限
        ledger.post_reading(Reading("U", "A", 6, 1))    # [5,7] 跨限 → 待定
        ledger.sign("P")
        ledger.sign("F")
        ledger.sign("U")

        handoff = ledger.handoff("b", ["P", "F", "U", "NEVER"])
        self.assertEqual([item.movement for item in handoff.passed], ["P"])
        self.assertEqual([item.movement for item in handoff.failed], ["F"])
        self.assertEqual([item.movement for item in handoff.pending], ["U"])
        self.assertEqual(handoff.unsigned, ("NEVER",))

    def test_handoff_after_resign_uses_new_verdict(self):
        ledger = build_ledger()
        ledger.post_reading(Reading("M1", "A", 2, 0))
        ledger.sign("M1")
        ledger.correct_reading(Reading("M1", "A", 9, 0), "late correction")
        self.assertEqual(ledger.handoff("b", ["M1"]).paused, ("M1",))
        ledger.sign("M1")
        handoff = ledger.handoff("b", ["M1"])
        self.assertEqual(handoff.paused, ())
        self.assertEqual([item.movement for item in handoff.failed], ["M1"])
        self.assertEqual(handoff.releasable, ())


class SnapshotReplayTests(unittest.TestCase):
    def test_each_signature_matches_recomputation_from_facts_as_of_then(self):
        # 随机交织更正与签发，事后逐快照回放，验证“签发以当时已落账测值为准”。
        rng = random.Random(20261130)
        ledger = Ledger(reference_bench="REF", limits={"M1": Limit(-5, 5), "M2": Limit(-5, 5)})
        ledger.post_transfer(Transfer("M1", "REF", "A", 1.0, 0.1))
        movements = ("M1", "M2")
        posted_keys = set()
        snapshots = []
        for step in range(40):
            movement = movements[step % 2]
            key = (movement, "A")
            if step % 3 == 0:
                value = rng.uniform(-8, 8)
                reading = Reading(movement, "A", round(value, 3), "0.05")
                if key in posted_keys:
                    ledger.correct_reading(reading, f"random correction {step}")
                else:
                    ledger.post_reading(reading)
                    posted_keys.add(key)
            else:
                if not ledger.is_paused(movement):
                    try:
                        snapshots.append(ledger.sign(movement))
                    except LedgerError:
                        pass
                else:
                    snapshots.append(ledger.sign(movement))

        self.assertTrue(snapshots)
        for signed in snapshots:
            transfers, readings = ledger.facts_as_of(signed.sequence)
            bias = estimate_bias(transfers, "REF")
            recomputed = judge_snapshot(readings, bias, {"M1": Limit(-5, 5), "M2": Limit(-5, 5)})
            self.assertEqual(recomputed[signed.movement].verdict, signed.verdict)
            self.assertEqual(
                recomputed[signed.movement].corrected_mean,
                signed.result.corrected_mean,
            )


class ConcurrencyTests(unittest.TestCase):
    def test_concurrent_corrections_and_signs_never_observe_half_state(self):
        ledger = build_ledger()
        ledger.post_reading(Reading("M1", "A", 2, 0))
        errors = []

        def worker(kind):
            try:
                for index in range(50):
                    if kind == "correct":
                        try:
                            ledger.correct_reading(
                                Reading("M1", "A", 2 + (index % 7), 0), f"worker {kind} {index}"
                            )
                        except LedgerError:
                            pass
                    else:
                        try:
                            ledger.sign("M1")
                        except LedgerError:
                            # 有效签发未失效时重签被拒，属于预期保护。
                            pass
            except Exception as exc:  # pragma: no cover - 并发下不应出现
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=("correct",)),
                   threading.Thread(target=worker, args=("sign",)),
                   threading.Thread(target=worker, args=("sign",))]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])

        # 最终状态自洽：历史链完整，当前版本号与落账次数一致。
        history = ledger.reading_history(("M1", "A"))
        self.assertEqual(history.revision, len(history.versions))
        for signed in ledger.signature_history("M1"):
            transfers, readings = ledger.facts_as_of(signed.sequence)
            bias = estimate_bias(transfers, "REF")
            verdict = judge_snapshot(readings, bias, {"M1": Limit(-5, 5)})["M1"].verdict
            self.assertEqual(verdict, signed.verdict)


if __name__ == "__main__":
    unittest.main()
