# Two Sum (C++17)

## Problem Description

Given an integer vector `nums` and an integer `target`, return **two distinct indices** `{i, j}` (`0 <= i, j < nums.size()`, `i != j`) such that `nums[i] + nums[j] == target`.

You may assume every valid test input has **at least one solution**. Return the pair of indices in any order.

Pay attention to **signed 32-bit integer overflow** when computing `target - nums[i]`!

## Function Signature

Implement `two_sum` in `solution.hpp`:

```cpp
#pragma once
#include <vector>

inline std::vector<int> two_sum(const std::vector<int>& nums, int target);
```

## Examples

**Example 1**
```text
Input:  nums = {2, 7, 11, 15}, target = 9
Output: {0, 1}
```

**Example 2**
```text
Input:  nums = {3, 2, 4}, target = 6
Output: {1, 2}
```

**Example 3**
```text
Input:  nums = {3, 3}, target = 6
Output: {0, 1}
```

## Constraints

- `2 <= nums.size() <= 10^5`
- `INT_MIN <= nums[i] <= INT_MAX`
- `INT_MIN <= target <= INT_MAX`
- Target time complexity: `O(n)`

## Self-Written Unit Tests (`test_user.cpp`)

Before submitting, add your own tests in `test_user.cpp` covering:
- Duplicate values (e.g., `{3, 3}` with `target = 6`)
- Negative numbers and zeros
- Extreme 32-bit values (`INT_MAX`, `INT_MIN`) where `target - nums[i]` would overflow `int`
- Ensuring the two returned indices are distinct and valid
