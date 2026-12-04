"""User-written unit tests for Two Sum (Python).

Add your own edge-case tests here and run them with `needcode test`.
You can also run `needcode check-ut` to verify your tests against the reference solution.
"""

import unittest

from solution import two_sum


class TestTwoSumUser(unittest.TestCase):
    def _assert_valid_pair(self, nums: list[int], target: int, result: list[int]) -> None:
        self.assertEqual(len(result), 2)
        i, j = result
        self.assertNotEqual(i, j)
        self.assertTrue(0 <= i < len(nums))
        self.assertTrue(0 <= j < len(nums))
        self.assertEqual(nums[i] + nums[j], target)

    def test_example_basic(self) -> None:
        nums = [2, 7, 11, 15]
        self._assert_valid_pair(nums, 9, two_sum(nums, 9))

    # TODO: Add more unit tests (duplicates, negatives, zeros, end-of-array pairs, etc.)


if __name__ == "__main__":
    unittest.main()
