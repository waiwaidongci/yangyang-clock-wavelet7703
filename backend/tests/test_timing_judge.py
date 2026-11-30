"""机芯走时三态判定的单元测试。"""
import unittest
from decimal import Decimal

from src.domain.timing.bias import BiasResult
from src.domain.timing.interval import Interval
from src.domain.timing.judge import MovementVerdict, judge_movement, judge_snapshot
from src.domain.timing.models import Limit, Reading


def bias_with(intervals, unknown=()):
    return BiasResult(
        reference="REF",
        intervals={"REF": Interval.point(0), **intervals},
        unknown=frozenset(unknown),
        consistent=not unknown,
    )


def reading(movement, bench, value, tol):
    return Reading(movement, bench, value, tol)


class SingleBenchVerdictTests(unittest.TestCase):
    def setUp(self):
        self.bias = bias_with({"A": Interval.point(1)})  # A 台恒定快 1
        self.limit = Limit(-5, 5)

    def test_all_possible_values_inside_limit_passes(self):
        # 测量 [3,4]，扣台差 1 → 修正 [2,3]，完全在 [-5,5] 内。
        result = judge_movement("M1", [reading("M1", "A", "3.5", 0.5)], self.bias, self.limit)
        self.assertEqual(result.verdict, MovementVerdict.PASS)
        self.assertEqual(result.corrected_mean, Interval(2, 3))
        self.assertEqual(result.used_benches, ("A",))

    def test_all_possible_values_above_limit_fails(self):
        # 测量 [9,10]，扣 1 → [8,9]，整体高于上限 5。
        result = judge_movement("M1", [reading("M1", "A", "9.5", 0.5)], self.bias, self.limit)
        self.assertEqual(result.verdict, MovementVerdict.FAIL)

    def test_all_possible_values_below_limit_fails(self):
        # 测量 [-11,-10]，扣 1 → [-12,-11]，整体低于下限 -5。
        result = judge_movement("M1", [reading("M1", "A", "-10.5", 0.5)], self.bias, self.limit)
        self.assertEqual(result.verdict, MovementVerdict.FAIL)

    def test_interval_straddling_upper_limit_is_pending(self):
        # 测量 [5,7]，扣 1 → [4,6]，一端在限内一端越限 → 判定不一。
        result = judge_movement("M1", [reading("M1", "A", 6, 1)], self.bias, self.limit)
        self.assertEqual(result.verdict, MovementVerdict.PENDING)

    def test_boundary_touch_counts_as_inside(self):
        # 修正区间 [3,5]，上端恰好压线 5，所有可能值仍在限内 → 合格。
        result = judge_movement("M1", [reading("M1", "A", 5, 1)], self.bias, self.limit)
        self.assertEqual(result.verdict, MovementVerdict.PASS)

    def test_lower_boundary_touch_counts_as_inside(self):
        # 测量 [-4,-2] 扣台差 1 → 修正 [-5,-3]，下端恰好压下限 -5 → 合格。
        result = judge_movement("M1", [reading("M1", "A", -3, 1)], self.bias, self.limit)
        self.assertEqual(result.verdict, MovementVerdict.PASS)


class MultiBenchTests(unittest.TestCase):
    def setUp(self):
        # A 台差区间 [0.9,1.1]，B 台差恒定 2，检定台零点。
        self.bias = bias_with({"A": Interval("0.9", "1.1"), "B": Interval.point(2)})
        self.limit = Limit(-10, 10)

    def test_average_of_corrected_intervals_across_benches(self):
        readings = [
            reading("M1", "A", 2, 0),   # 修正 [0.9, 1.1]
            reading("M1", "B", 3, 0),   # 修正 [1, 1]
        ]
        result = judge_movement("M1", readings, self.bias, self.limit)
        # 端点均值：低 (0.9+1)/2=0.95，高 (1.1+1)/2=1.05
        self.assertEqual(result.corrected_mean, Interval("0.95", "1.05"))
        self.assertEqual(result.verdict, MovementVerdict.PASS)
        self.assertEqual(result.used_benches, ("A", "B"))
        self.assertEqual(result.blocked_benches, ())

    def test_extreme_corrected_mean_drives_fail(self):
        # 最偏端点整体越上限才判超限。
        readings = [
            reading("M1", "A", 100, 0),  # 修正 [98.9, 99.1]
            reading("M1", "B", 20, 0),   # 修正 [18, 18]
        ]
        result = judge_movement("M1", readings, self.bias, self.limit)
        # 均值区间约 [58.45, 58.55]，整体高于 10。
        self.assertEqual(result.verdict, MovementVerdict.FAIL)

    def test_undetermined_bench_blocks_verdict(self):
        bias = bias_with({"A": Interval.point(1)}, unknown=("B",))
        readings = [
            reading("M1", "A", 2, 0),
            reading("M1", "B", 100, 0),  # B 台台差解不出，无法修正
        ]
        result = judge_movement("M1", readings, bias, self.limit)
        self.assertEqual(result.verdict, MovementVerdict.PENDING)
        self.assertEqual(result.blocked_benches, ("B",))
        self.assertTrue(result.reasons)

    def test_all_benches_undetermined_is_pending(self):
        bias = bias_with({}, unknown=("A", "B"))
        result = judge_movement(
            "M1", [reading("M1", "A", 1, 0), reading("M1", "B", 2, 0)], bias, self.limit
        )
        self.assertEqual(result.verdict, MovementVerdict.PENDING)
        self.assertIsNone(result.corrected_mean)
        self.assertFalse(result.decided)


class SnapshotTests(unittest.TestCase):
    def test_judge_snapshot_groups_movements(self):
        bias = bias_with({"A": Interval.point(0)})
        results = judge_snapshot(
            [reading("M1", "A", 1, 0), reading("M2", "A", 99, 0)],
            bias,
            {"M1": Limit(-5, 5), "M2": Limit(-5, 5)},
        )
        self.assertEqual(results["M1"].verdict, MovementVerdict.PASS)
        self.assertEqual(results["M2"].verdict, MovementVerdict.FAIL)

    def test_missing_limit_is_pending_not_silent_pass(self):
        bias = bias_with({"A": Interval.point(0)})
        results = judge_snapshot([reading("M1", "A", 1, 0)], bias, {})
        self.assertEqual(results["M1"].verdict, MovementVerdict.PENDING)
        self.assertTrue(results["M1"].reasons)


if __name__ == "__main__":
    unittest.main()
