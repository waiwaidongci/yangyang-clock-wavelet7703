"""台差差分约束求解的单元测试。"""
import unittest
from decimal import Decimal

from src.domain.timing.bias import estimate_bias
from src.domain.timing.interval import Interval
from src.domain.timing.models import Transfer


def transfer(movement, source, target, diff, tol):
    return Transfer(movement, source, target, diff, tol)


class SingleTransferTests(unittest.TestCase):
    def test_reference_is_zero_point(self):
        result = estimate_bias([transfer("M1", "REF", "A", 0.6, 0.2)], "REF")
        self.assertTrue(result.consistent)
        self.assertEqual(result.interval_of("REF"), Interval.point(0))

    def test_single_edge_gives_diff_plus_minus_tolerance(self):
        # 0.6 - 0.2 <= b_A - b_REF <= 0.6 + 0.2
        result = estimate_bias([transfer("M1", "REF", "A", "0.6", "0.2")], "REF")
        self.assertEqual(result.interval_of("A"), Interval("0.4", "0.8"))
        self.assertEqual(result.unknown, frozenset())

    def test_reverse_direction_flips_signs(self):
        # A -> REF, diff -0.6 等价于 REF -> A, diff 0.6
        result = estimate_bias([transfer("M1", "A", "REF", "-0.6", "0.2")], "REF")
        self.assertEqual(result.interval_of("A"), Interval("0.4", "0.8"))

    def test_zero_tolerance_pins_exact_bias(self):
        result = estimate_bias([transfer("M1", "REF", "A", 1, 0)], "REF")
        self.assertEqual(result.interval_of("A"), Interval.point(1))


class ChainedTransferTests(unittest.TestCase):
    def test_two_hop_chain_sums_constraints(self):
        transfers = [
            transfer("M1", "REF", "A", "1.0", "0.1"),
            transfer("M2", "A", "B", "2.0", "0.2"),
        ]
        result = estimate_bias(transfers, "REF")
        # b_A ∈ [0.9, 1.1], b_B - b_A ∈ [1.8, 2.2] → b_B ∈ [2.7, 3.3]
        self.assertEqual(result.interval_of("A"), Interval("0.9", "1.1"))
        self.assertEqual(result.interval_of("B"), Interval("2.7", "3.3"))

    def test_parallel_observations_intersect_feasible_ranges(self):
        # 两条独立换台都约束 REF -> A，可行区间是各自区间的交集。
        transfers = [
            transfer("M1", "REF", "A", "1.0", "0.5"),   # [0.5, 1.5]
            transfer("M2", "REF", "A", "1.1", "0.2"),   # [0.9, 1.3]
        ]
        result = estimate_bias(transfers, "REF")
        self.assertEqual(result.interval_of("A"), Interval("0.9", "1.3"))


class DisconnectedAndContradictionTests(unittest.TestCase):
    def test_disconnected_bench_is_undetermined(self):
        # B 台只出现在一条与检定台无关的孤立边上，图上不可达。
        transfers = [
            transfer("M1", "REF", "A", "1.0", "0.1"),
            transfer("M2", "B", "C", "1.0", "0.1"),
        ]
        result = estimate_bias(transfers, "REF")
        self.assertIn("A", result.intervals)
        self.assertIsNone(result.interval_of("B"))
        self.assertIsNone(result.interval_of("C"))
        self.assertEqual(result.unknown, frozenset({"B", "C"}))
        self.assertTrue(result.consistent)

    def test_contradictory_constraints_negative_cycle(self):
        # 精确约束 b_A = 1 与 b_A = 2 无法同时成立（零误差负环）。
        transfers = [
            transfer("M1", "REF", "A", 1, 0),
            transfer("M2", "REF", "A", 2, 0),
        ]
        result = estimate_bias(transfers, "REF")
        self.assertFalse(result.consistent)
        self.assertIsNone(result.interval_of("A"))
        self.assertEqual(set(result.unknown), {"A"})
        # 检定台零点始终保留。
        self.assertEqual(result.interval_of("REF"), Interval.point(0))

    def test_consistent_cycle_narrows_the_estimate(self):
        # 三角形闭合：REF->A [0.9,1.1], A->B [0.9,1.1], REF->B 直接 [1.95,2.05]
        transfers = [
            transfer("M1", "REF", "A", "1.0", "0.1"),
            transfer("M2", "A", "B", "1.0", "0.1"),
            transfer("M3", "REF", "B", "2.0", "0.05"),
        ]
        result = estimate_bias(transfers, "REF")
        self.assertTrue(result.consistent)
        self.assertEqual(result.interval_of("B"), Interval("1.95", "2.05"))

    def test_empty_transfers_leave_only_reference(self):
        result = estimate_bias([], "REF")
        self.assertTrue(result.consistent)
        self.assertEqual(set(result.intervals), {"REF"})
        self.assertEqual(result.unknown, frozenset())


if __name__ == "__main__":
    unittest.main()
