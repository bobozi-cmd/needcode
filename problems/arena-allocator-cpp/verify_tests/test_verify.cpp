#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <limits>
#include <string>
#include <type_traits>

#include "solution.hpp"

static_assert(!std::is_copy_constructible_v<Arena>, "Arena must not be copy constructible");
static_assert(!std::is_copy_assignable_v<Arena>, "Arena must not be copy assignable");
static_assert(!std::is_move_constructible_v<Arena>, "Arena must not be move constructible");
static_assert(!std::is_move_assignable_v<Arena>, "Arena must not be move assignable");

namespace {

void check(bool cond, const std::string& label) {
    if (!cond) {
        std::cerr << "[FAIL] " << label << "\n";
        std::exit(1);
    }
}

bool is_aligned(const void* ptr, std::size_t alignment) {
    return (reinterpret_cast<std::uintptr_t>(ptr) % alignment) == 0;
}

bool all_bytes_equal(const std::byte* ptr, std::size_t len, std::byte expected) {
    for (std::size_t i = 0; i < len; ++i) {
        if (ptr[i] != expected) {
            return false;
        }
    }
    return true;
}

}  // namespace

int main() {
    constexpr std::size_t max_align = alignof(std::max_align_t);
    constexpr std::size_t max_size = std::numeric_limits<std::size_t>::max();
    constexpr std::size_t top_pow2 = std::size_t{1} << (sizeof(std::size_t) * 8 - 1);

    // 1. Zero-capacity arena & reset idempotency
    {
        Arena empty(0);
        check(empty.allocate(1, 1) == nullptr, "empty_allocate_fails");
        check(empty.allocate(0, 1) == nullptr, "empty_zero_bytes_fails");
        empty.reset();
        check(empty.allocate(1, 1) == nullptr, "empty_allocate_after_reset_fails");
    }

    // 2. Invalid arguments, overflow safety, and unchanged offset on failure
    {
        Arena arena(2 * max_align);
        auto* base = static_cast<std::byte*>(arena.allocate(1, 1));
        check(base != nullptr, "base_alloc_non_null");

        check(arena.allocate(2 * max_align, max_align) == nullptr, "oversize_aligned_fails");
        check(arena.allocate(max_size, 1) == nullptr, "size_max_align1_fails");
        check(arena.allocate(max_size - 3, 8) == nullptr, "size_max_minus3_align8_fails");
        check(arena.allocate(0, 1) == nullptr, "zero_bytes_fails");
        check(arena.allocate(1, 0) == nullptr, "zero_align_fails");
        check(arena.allocate(1, 3) == nullptr, "non_pow2_align3_fails");
        check(arena.allocate(1, 6) == nullptr, "non_pow2_align6_fails");
        check(arena.allocate(1, 2 * max_align) == nullptr, "over_max_align_fails");
        check(arena.allocate(1, top_pow2) == nullptr, "top_pow2_align_fails");
        check(arena.allocate(max_align + 1, max_align) == nullptr, "padding_plus_bytes_overflow_capacity");

        auto* aligned = static_cast<std::byte*>(arena.allocate(max_align));
        check(aligned == base + max_align, "default_max_align_placement_after_failures");
        check(is_aligned(aligned, max_align), "default_max_align_address");
        check(arena.allocate(1, 1) == nullptr, "arena_exhausted");

        arena.reset();
        auto* full = static_cast<std::byte*>(arena.allocate(2 * max_align, 1));
        check(full == base, "reset_reuses_from_base");
        std::memset(full, 0x5A, 2 * max_align);
        check(all_bytes_equal(full, 2 * max_align, std::byte{0x5A}), "reset_full_write_readback");
        check(arena.allocate(1, 1) == nullptr, "exhausted_after_full_realloc");
    }

    // 3. Failed aligned allocation must NOT advance offset by padding
    {
        Arena padding(2 * max_align);
        auto* start = static_cast<std::byte*>(padding.allocate(1, 1));
        check(start != nullptr, "padding_start_alloc");
        check(padding.allocate(max_align + 1, max_align) == nullptr, "padding_failed_aligned_alloc");
        auto* rest = static_cast<std::byte*>(padding.allocate(2 * max_align - 1, 1));
        check(rest == start + 1, "padding_offset_unchanged_after_failure");
    }

    // 4. Mixed alignments (1, 2, 4, 8, max_align_t) + non-overlap data write/readback
    {
        Arena mixed(128);
        auto* p1 = static_cast<std::byte*>(mixed.allocate(1, 1));
        auto* p2 = static_cast<std::byte*>(mixed.allocate(2, 2));
        auto* p3 = static_cast<std::byte*>(mixed.allocate(3, 4));
        auto* p4 = static_cast<std::byte*>(mixed.allocate(5, 8));
        auto* p5 = static_cast<std::byte*>(mixed.allocate(max_align, max_align));

        check(p1 != nullptr && is_aligned(p1, 1), "mixed_p1_align1");
        check(p2 != nullptr && is_aligned(p2, 2) && p2 >= p1 + 1, "mixed_p2_align2");
        check(p3 != nullptr && is_aligned(p3, 4) && p3 >= p2 + 2, "mixed_p3_align4");
        check(p4 != nullptr && is_aligned(p4, 8) && p4 >= p3 + 3, "mixed_p4_align8");
        check(p5 != nullptr && is_aligned(p5, max_align) && p5 >= p4 + 5, "mixed_p5_max_align");

        std::memset(p1, 0x11, 1);
        std::memset(p2, 0x22, 2);
        std::memset(p3, 0x33, 3);
        std::memset(p4, 0x44, 5);
        std::memset(p5, 0x55, max_align);

        check(all_bytes_equal(p1, 1, std::byte{0x11}), "mixed_p1_no_corruption");
        check(all_bytes_equal(p2, 2, std::byte{0x22}), "mixed_p2_no_corruption");
        check(all_bytes_equal(p3, 3, std::byte{0x33}), "mixed_p3_no_corruption");
        check(all_bytes_equal(p4, 5, std::byte{0x44}), "mixed_p4_no_corruption");
        check(all_bytes_equal(p5, max_align, std::byte{0x55}), "mixed_p5_no_corruption");

        // Multi-round reset & reuse
        for (int round = 0; round < 3; ++round) {
            mixed.reset();
            auto* q = static_cast<std::byte*>(mixed.allocate(128, 1));
            check(q == p1, "multi_round_reset_same_base");
            std::byte pat{static_cast<unsigned char>(0xA0 + round)};
            std::memset(q, static_cast<int>(pat), 128);
            check(all_bytes_equal(q, 128, pat), "multi_round_reset_readback");
            check(mixed.allocate(1, 1) == nullptr, "multi_round_reset_full");
        }
    }

    std::cout << "All verification tests passed.\n";
    return 0;
}
