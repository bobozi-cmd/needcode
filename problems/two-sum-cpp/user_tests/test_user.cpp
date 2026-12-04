#include <cstdint>
#include <cstdlib>
#include <iostream>
#include <string>
#include <vector>

#include "solution.hpp"

namespace {

void check_pair(const std::vector<int>& nums, int target, const std::string& label) {
    auto res = two_sum(nums, target);
    if (res.size() != 2) {
        std::cerr << "[FAIL] " << label << ": expected 2 indices, got " << res.size() << "\n";
        std::exit(1);
    }
    int i = res[0];
    int j = res[1];
    if (i == j || i < 0 || j < 0 ||
        static_cast<std::size_t>(i) >= nums.size() ||
        static_cast<std::size_t>(j) >= nums.size()) {
        std::cerr << "[FAIL] " << label << ": invalid indices (" << i << ", " << j << ")\n";
        std::exit(1);
    }
    int64_t sum = static_cast<int64_t>(nums[i]) + static_cast<int64_t>(nums[j]);
    if (sum != static_cast<int64_t>(target)) {
        std::cerr << "[FAIL] " << label << ": nums[" << i << "] + nums[" << j
                  << "] = " << sum << " != " << target << "\n";
        std::exit(1);
    }
    std::cout << "[PASS] " << label << "\n";
}

}  // namespace

int main() {
    check_pair({2, 7, 11, 15}, 9, "example_basic");

    // TODO: Add your own unit tests (duplicates, negatives, zeros, INT_MIN/INT_MAX, etc.)
    std::cout << "All user tests passed.\n";
    return 0;
}
