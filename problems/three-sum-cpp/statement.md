# Three Sum (C++17, CMake + GTest)

## Problem Description

Given an integer vector `nums`, return **all unique triplets** `{nums[i], nums[j], nums[k]}` such that:

- `i != j`, `i != k`, and `j != k`
- `nums[i] + nums[j] + nums[k] == 0`

The solution set **must not contain duplicate triplets** (for example, `{-1, 0, 1}` and `{0, 1, -1}` are considered the same triplet and must appear at most once). Triplets and elements within each triplet may be returned in any order.

Pay attention to **signed 32-bit integer overflow** when summing three `int` values (use `int64_t` for summation).

## Function Signature

Implement `three_sum` in `solution.hpp`:

```cpp
#pragma once
#include <vector>

inline std::vector<std::vector<int>> three_sum(std::vector<int> nums);
```

## Examples

**Example 1**
```text
Input:  nums = {-1, 0, 1, 2, -1, -4}
Output: {{-1, -1, 2}, {-1, 0, 1}}
```

**Example 2**
```text
Input:  nums = {0, 1, 1}
Output: {}
```

**Example 3**
```text
Input:  nums = {0, 0, 0}
Output: {{0, 0, 0}}
```

## Constraints

- `0 <= nums.size() <= 3000`
- `INT_MIN <= nums[i] <= INT_MAX`
- Target time complexity: `O(n^2)`

## Manual Build & Test (CMake + GoogleTest)

You can compile and run your GoogleTest suite manually inside the `pokeymans` container (`needcode shell`):

```bash
cmake -B build && cmake --build build && ctest --test-dir build --output-on-failure
# Or run the test binary directly:
./build/user_tests
```

## Self-Written Unit Tests (`test_user.cpp`)

Add your own GoogleTest `TEST(...)` cases in `test_user.cpp` covering:
- Arrays with fewer than 3 elements (`{}`, `{0}`, `{0, 0}`)
- Multiple zeros (`{0, 0, 0, 0}`) producing only one `{0, 0, 0}` triplet
- Heavy duplicates verifying strict deduplication
- No-solution inputs (all positive or all negative)
- Overflow-prone values such as `{INT_MIN, 1, INT_MAX}`
