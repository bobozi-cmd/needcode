"""Hidden verification unit tests for Two Sum (Python)."""

import time
import unittest

from solution import two_sum


class TestTwoSumVerify(unittest.TestCase):
    def _check(self, nums: list[int], target: int) -> None:
        original = list(nums)
        res = two_sum(nums, target)
        self.assertEqual(nums, original, "Input list must not be mutated")
        self.assertIsInstance(res, list)
        self.assertEqual(len(res), 2)
        i, j = res
        self.assertIsInstance(i, int)
        self.assertIsInstance(j, int)
        self.assertNotEqual(i, j, "Must return two distinct indices")
        self.assertTrue(0 <= i < len(nums), f"Index out of range: {i}")
        self.assertTrue(0 <= j < len(nums), f"Index out of range: {j}")
        self.assertEqual(nums[i] + nums[j], target)

    def test_examples(self) -> None:
        self._check([2, 7, 11, 15], 9)
        self._check([3, 2, 4], 6)
        self._check([3, 3], 6)

    def test_negatives_and_zeros(self) -> None:
        self._check([-3, 4, 3, 90], 0)
        self._check([-10, -20, -30, -40, -50], -90)
        self._check([0, 4, 3, 0], 0)

    def test_duplicate_not_reusing_same_element(self) -> None:
        # 5 + 5 == 10, but 5 only appears once; valid pair is 2 + 8
        self._check([5, 2, 8, 1], 10)

    def test_large_linear_time(self) -> None:
        n = 50_000
        nums = list(range(n))
        target = (n - 2) + (n - 1)
        t0 = time.monotonic()
        self._check(nums, target)
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 2.0, f"Expected O(n) solution; took {elapsed:.2f}s")


if __name__ == "__main__":
    unittest.main()
