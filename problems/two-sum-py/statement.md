# Two Sum (Python)

## Problem Description

Given an array of integers `nums` and an integer `target`, return **indices of the two numbers** such that they add up to `target`.

You may assume that each input has **at least one valid solution**, and you may **not** use the same element twice (`i != j`).

Return the two indices as a 2-element list `[i, j]` in any order. Do not mutate the input list `nums`.

## Function Signature

Implement `two_sum` in `solution.py`:

```python
def two_sum(nums: list[int], target: int) -> list[int]:
    ...
```

## Examples

**Example 1**
```text
Input:  nums = [2, 7, 11, 15], target = 9
Output: [0, 1]
```

**Example 2**
```text
Input:  nums = [3, 2, 4], target = 6
Output: [1, 2]
```

**Example 3**
```text
Input:  nums = [3, 3], target = 6
Output: [0, 1]
```

## Constraints

- `2 <= len(nums) <= 10^5`
- `-10^9 <= nums[i] <= 10^9`
- `-2 * 10^9 <= target <= 2 * 10^9`
- Target time complexity: `O(n)`

## Self-Written Unit Tests (`test_user.py`)

Before submitting, add your own unit tests in `test_user.py` covering:
- Duplicate values (e.g., `[3, 3]` with `target = 6`, ensuring you don't reuse the same index)
- Negative numbers and zeros
- Pair appearing at the very end of the array
- Verification that the returned indices are distinct and sum to `target`
