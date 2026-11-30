"""区间运算的单元测试。"""
import unittest
from decimal import Decimal

from src.domain.timing.interval import Interval, as_decimal


class IntervalArithmeticTests(unittest.TestCase):
    def test_point_interval(self):
        point = Interval.point("1.5")
        self.assertEqual(point.low, Decimal("1.5"))
        self.assertEqual(point.high, Decimal("1.5"))
        self.assertEqual(point.width, Decimal(0))

    def test_from_uncertainty(self):
        interval = Interval.from_uncertainty(2, "0.25")
        self.assertEqual(interval, Interval("1.75", "2.25"))

    def test_decimal_inputs_avoid_binary_artifacts(self):
        # 0.1 + 0.2 在二进制浮点下不是 0.3，十进制输入必须精确。
        interval = Interval.from_uncertainty(0.1, 0.2)
        self.assertEqual(interval.low, Decimal("-0.1"))
        self.assertEqual(interval.high, Decimal("0.3"))

    def test_addition_uses_outer_endpoints(self):
        self.assertEqual(Interval(1, 2) + Interval(3, 5), Interval(4, 7))

    def test_subtraction_uses_cross_endpoints(self):
        # [1,2] - [3,5] = [1-5, 2-3]
        self.assertEqual(Interval(1, 2) - Interval(3, 5), Interval(-4, -1))

    def test_negation_swaps_endpoints(self):
        self.assertEqual(-Interval(1, 2), Interval(-2, -1))

    def test_negative_scale_flips_endpoints(self):
        self.assertEqual(Interval(1, 2).scale(-1), Interval(-2, -1))

    def test_invalid_bounds_rejected(self):
        with self.assertRaises(ValueError):
            Interval(2, 1)
        with self.assertRaises(ValueError):
            Interval.from_uncertainty(1, -0.1)

    def test_boolean_is_not_a_number(self):
        with self.assertRaises(TypeError):
            as_decimal(True)

    def test_non_finite_rejected(self):
        with self.assertRaises(Exception):
            as_decimal("NaN")


class IntervalRelationTests(unittest.TestCase):
    def test_contains_includes_boundary_touch(self):
        allowed = Interval(0, 10)
        self.assertTrue(allowed.contains(Interval(0, 10)))
        self.assertTrue(allowed.contains(Interval(0, 0)))
        self.assertTrue(allowed.contains(Interval(10, 10)))
        self.assertFalse(allowed.contains(Interval(-1, 5)))
        self.assertFalse(allowed.contains(Interval(5, 11)))

    def test_strict_relations_exclude_touch(self):
        allowed = Interval(0, 10)
        self.assertTrue(Interval(10, 12).strictly_above(allowed) is False)  # 相切不算
        self.assertTrue(Interval("10.0001", 12).strictly_above(allowed))
        self.assertTrue(Interval(-5, 0).strictly_below(allowed) is False)   # 相切不算
        self.assertTrue(Interval(-5, "-0.0001").strictly_below(allowed))


if __name__ == "__main__":
    unittest.main()
