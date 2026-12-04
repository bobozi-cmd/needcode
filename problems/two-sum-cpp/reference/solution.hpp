#pragma once

#include <cstdint>
#include <unordered_map>
#include <vector>

inline std::vector<int> two_sum(const std::vector<int>& nums, int target) {
    std::unordered_map<int64_t, int> seen;
    seen.reserve(nums.size());
    const int64_t target64 = static_cast<int64_t>(target);
    for (int i = 0; i < static_cast<int>(nums.size()); ++i) {
        const int64_t val = static_cast<int64_t>(nums[i]);
        const int64_t need = target64 - val;
        auto it = seen.find(need);
        if (it != seen.end()) {
            return {it->second, i};
        }
        seen[val] = i;
    }
    return {};
}
