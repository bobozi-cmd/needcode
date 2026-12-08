#pragma once

#include <algorithm>
#include <cstdint>
#include <vector>

inline std::vector<std::vector<int>> three_sum(std::vector<int> nums) {
    std::vector<std::vector<int>> result;
    const std::size_t n = nums.size();
    if (n < 3) {
        return result;
    }

    std::sort(nums.begin(), nums.end());

    for (std::size_t i = 0; i + 2 < n; ++i) {
        if (nums[i] > 0) {
            break;
        }
        if (i > 0 && nums[i] == nums[i - 1]) {
            continue;
        }

        std::size_t left = i + 1;
        std::size_t right = n - 1;
        const int64_t anchor = static_cast<int64_t>(nums[i]);

        while (left < right) {
            const int64_t sum = anchor + static_cast<int64_t>(nums[left]) + static_cast<int64_t>(nums[right]);
            if (sum == 0) {
                result.push_back({nums[i], nums[left], nums[right]});
                const int lv = nums[left];
                const int rv = nums[right];
                while (left < right && nums[left] == lv) {
                    ++left;
                }
                while (left < right && nums[right] == rv) {
                    --right;
                }
            } else if (sum < 0) {
                ++left;
            } else {
                --right;
            }
        }
    }
    return result;
}
