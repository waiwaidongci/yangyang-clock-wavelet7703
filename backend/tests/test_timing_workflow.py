"""题述业务规则的端到端叙事测试。

用一个四人检验台小场景，把台差估计、走时判定、晚到更正、改判暂停与
批次交接串成一条主线，确保各模块拼起来后语义与题述逐句对应。
"""
import unittest

from src.domain.timing.bias import estimate_bias
from src.domain.timing.interval import Interval
from src.domain.timing.judge import MovementVerdict
from src.domain.timing.ledger import Ledger
from src.domain.timing.models import Limit, Reading, Transfer


class EndToEndWorkflowTests(unittest.TestCase):
    def test_full_timing_judgement_workflow(self):
        # 检定台 REF 为零点；A、B 两台通过同一机芯 M0 的换台记录入网。
        ledger = Ledger(
            reference_bench="REF",
            limits={"M1": Limit(-3, 3), "M2": Limit(-3, 3), "M3": Limit(-3, 3)},
        )
        ledger.post_transfer(Transfer("M0", "REF", "A", 1.0, 0.2))   # b_A ∈ [0.8, 1.2]
        ledger.post_transfer(Transfer("M0", "A", "B", -0.5, 0.1))    # b_B - b_A ∈ [-0.6,-0.4]

        # 规则一：台差可行区间可解，且检定台恒为零点。
        bias = estimate_bias(ledger.current_transfers(), "REF")
        self.assertTrue(bias.consistent)
        self.assertEqual(bias.interval_of("REF"), Interval.point(0))
        self.assertEqual(bias.interval_of("A"), Interval("0.8", "1.2"))
        # b_B：下界 0.8-0.6=0.2，上界 1.2-0.4=0.8
        self.assertEqual(bias.interval_of("B"), Interval("0.2", "0.8"))

        # 规则二：三个机芯各自落测值并签发。
        ledger.post_reading(Reading("M1", "A", 1.5, 0.2))   # 修正 [0.1, 0.9] → 合格
        ledger.post_reading(Reading("M2", "B", 10.0, 0.0))  # 修正 [9.2, 9.8] → 超限
        ledger.post_reading(Reading("M3", "A", 4.0, 0.0))   # 修正 [2.8, 3.2] → 跨限待定
        s1, s2, s3 = ledger.sign("M1"), ledger.sign("M2"), ledger.sign("M3")
        self.assertEqual((s1.verdict, s2.verdict, s3.verdict),
                         (MovementVerdict.PASS, MovementVerdict.FAIL, MovementVerdict.PENDING))

        # 规则三：交接单按判定分桶，合格件可走。
        handoff = ledger.handoff("night-batch", ["M1", "M2", "M3"])
        self.assertEqual([item.movement for item in handoff.releasable], ["M1"])
        self.assertEqual([item.movement for item in handoff.failed], ["M2"])

        # 规则四：M1 的晚到更正把它从合格改成超限；原签与当时测值仍可回读。
        original_value = ledger.reading_history(("M1", "A")).versions[0].value
        ledger.correct_reading(Reading("M1", "A", 9.0, 0.2), "night shift correction")
        self.assertEqual(original_value, 1.5)
        self.assertTrue(ledger.is_paused("M1"))
        original_signature = ledger.signature_history("M1")[0]
        self.assertTrue(original_signature.superseded)
        self.assertEqual(original_signature.verdict, MovementVerdict.PASS)

        # 暂停期间交接：M1 被剔除，同批未改判的 M2/M3 照常留在各自桶内。
        paused_handoff = ledger.handoff("night-batch", ["M1", "M2", "M3"])
        self.assertEqual(paused_handoff.paused, ("M1",))
        self.assertEqual([item.movement for item in paused_handoff.failed], ["M2"])
        self.assertEqual([item.movement for item in paused_handoff.pending], ["M3"])

        # 规则五：重签按新判定办理（M1 变为超限），交接单恢复完整。
        re_signed = ledger.sign("M1")
        self.assertEqual(re_signed.version, 2)
        self.assertEqual(re_signed.verdict, MovementVerdict.FAIL)
        final_handoff = ledger.handoff("night-batch", ["M1", "M2", "M3"])
        self.assertEqual(final_handoff.paused, ())
        self.assertEqual(
            sorted(item.movement for item in final_handoff.failed), ["M1", "M2"]
        )
        self.assertEqual(final_handoff.releasable, ())

    def test_undisconnected_bench_whole_movement_is_pending(self):
        # 台差解不出：C 台与检定台之间没有任何换台路径。
        ledger = Ledger(reference_bench="REF", limits={"M1": Limit(-3, 3)})
        ledger.post_transfer(Transfer("M0", "REF", "A", 1.0, 0.1))
        ledger.post_reading(Reading("M1", "C", 1.0, 0.0))
        signed = ledger.sign("M1")
        self.assertEqual(signed.verdict, MovementVerdict.PENDING)
        self.assertEqual(signed.result.blocked_benches, ("C",))


if __name__ == "__main__":
    unittest.main()
