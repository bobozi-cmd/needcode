#include <algorithm>
#include <chrono>
#include <climits>
#include <cstdint>
#include <vector>

#include <gtest/gtest.h>

#include "solution.hpp"

namespace {

std::vector<std::vector<int>> canonicalize(std::vector<std::vector<int>> triplets) {
    for (auto& t : triplets) {
        std::sort(t.begin(), t.end());
    }
    std::sort(triplets.begin(), triplets.end());
    return triplets;
}

void expect_triplets(const std::vector<int>& nums, std::vector<std::vector<int>> expected) {
    auto raw = three_sum(nums);
    for (const auto& t : raw) {
        ASSERT_EQ(t.size(), 3U) << "Every returned triplet must contain exactly 3 elements";
        int64_t sum = static_cast<int64_t>(t[0]) + static_cast<int64_t>(t[1]) + static_cast<int64_t>(t[2]);
        EXPECT_EQ(sum, 0) << "Triplet must sum to 0";
    }
    auto got = canonicalize(raw);
    // Ensure no duplicate triplets were emitted
    for (std::size_t i = 1; i < got.size(); ++i) {
        EXPECT_NE(got[i], got[i - 1]) << "Duplicate triplet returned";
    }
    EXPECT_EQ(got, canonicalize(std::move(expected)));
}

}  // namespace

TEST(ThreeSumVerifyTest, StandardExamples) {
    expect_triplets({-1, 0, 1, 2, -1, -4}, {{-1, -1, 2}, {-1, 0, 1}});
    expect_triplets({0, 1, 1}, {});
    expect_triplets({0, 0, 0}, {{0, 0, 0}});
}

TEST(ThreeSumVerifyTest, ShortAndEmptyInputs) {
    expect_triplets({}, {});
    expect_triplets({0}, {});
    expect_triplets({0, 0}, {});
    expect_triplets({-1, 1}, {});
}

TEST(ThreeSumVerifyTest, HeavyDuplicatesAndMultipleZeros) {
    expect_triplets({0, 0, 0, 0, 0}, {{0, 0, 0}});
    expect_triplets({-2, -2, 0, 0, 2, 2}, {{-2, 0, 2}});
    expect_triplets({-1, -1, -1, 2, 2, 0, 0, 1, 1}, {{-1, -1, 2}, {-1, 0, 1}});
    expect_triplets({-4, -2, -2, -2, 0, 1, 2, 2, 2, 3, 3, 4, 4, 6, 6},
                    {{-4, -2, 6}, {-4, 0, 4}, {-4, 1, 3}, {-4, 2, 2}, {-2, -2, 4}, {-2, 0, 2}});
}

TEST(ThreeSumVerifyTest, NoSolution) {
    expect_triplets({1, 2, 3, 4, 5}, {});
    expect_triplets({-5, -4, -3, -2, -1}, {});
}

TEST(ThreeSumVerifyTest, SignedInt32OverflowSafe) {
    // INT_MIN (-2147483648) + 1 + INT_MAX (2147483647) == 0
    expect_triplets({INT_MIN, 1, INT_MAX, 0, 0}, {{INT_MIN, 1, INT_MAX}});
    expect_triplets({INT_MIN, INT_MIN, INT_MAX, INT_MAX, 1}, {{INT_MIN, 1, INT_MAX}});
}

TEST(ThreeSumVerifyTest, QuadraticPerformanceSanity) {
    std::vector<int> nums;
    nums.reserve(1500);
    for (int i = -750; i < 750; ++i) {
        nums.push_back(i);
    }
    auto t0 = std::chrono::steady_clock::now();
    auto res = three_sum(nums);
    auto ms = std::chrono::duration_cast<std::chrono::milliseconds>(
                  std::chrono::steady_clock::now() - t0)
                  .count();
    EXPECT_GT(res.size(), 100000U);
    EXPECT_LT(ms, 1500) << "Expected O(n^2) solution; took " << ms << " ms";
}
