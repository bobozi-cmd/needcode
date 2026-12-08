#include <algorithm>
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

}  // namespace

TEST(ThreeSumUserTest, ExampleBasic) {
    auto got = canonicalize(three_sum({-1, 0, 1, 2, -1, -4}));
    std::vector<std::vector<int>> expected = {{-1, -1, 2}, {-1, 0, 1}};
    EXPECT_EQ(got, expected);
}

TEST(ThreeSumUserTest, AllZeros) {
    auto got = canonicalize(three_sum({0, 0, 0}));
    std::vector<std::vector<int>> expected = {{0, 0, 0}};
    EXPECT_EQ(got, expected);
}

// TODO: Add more GoogleTest cases (empty/short arrays, heavy duplicates,
//       no-solution inputs, INT_MIN/INT_MAX overflow edge cases, etc.)
