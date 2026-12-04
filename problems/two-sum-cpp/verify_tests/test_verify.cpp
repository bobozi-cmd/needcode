#include <chrono>
#include <climits>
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
    check_pair({2, 7, 11, 15}, 9, "example_1");
    check_pair({3, 2, 4}, 6, "example_2");
    check_pair({3, 3}, 6, "example_3_duplicates");
    check_pair({-3, 4, 3, 90}, 0, "negatives_zero_sum");
    check_pair({-10, -20, -30, -40, -50}, -90, "all_negatives");
    check_pair({0, 4, 3, 0}, 0, "duplicate_zeros");
    check_pair({5, 2, 8, 1}, 10, "no_self_reuse");
    check_pair({INT_MIN, 1, INT_MAX, -1}, -1, "int_min_max_overflow_safe");

    const int n = 50000;
    std::vector<int> big(n);
    for (int i = 0; i < n; ++i) {
        big[i] = i;
    }
    int target = (n - 2) + (n - 1);
    auto t0 = std::chrono::steady_clock::now();
    check_pair(big, target, "large_linear_50k");
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(
                  std::chrono::steady_clock::now() - t0)
                  .count();
    if (ms > 1500) {
        std::cerr << "[FAIL] large_linear_50k too slow (" << ms << " ms), expected O(n)\n";
        return 1;
    }

    std::cout << "All verification tests passed (" << ms << " ms on 50k).\n";
    return 0;
}
