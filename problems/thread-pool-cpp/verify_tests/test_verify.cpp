#include <array>
#include <atomic>
#include <chrono>
#include <cstdlib>
#include <functional>
#include <future>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <string_view>
#include <thread>
#include <type_traits>
#include <utility>
#include <vector>
#include "solution.hpp"

using namespace std::chrono_literals;

static_assert(!std::is_copy_constructible_v<ThreadPool>, "C1 copy construction");
static_assert(!std::is_copy_assignable_v<ThreadPool>, "C1 copy assignment");
static_assert(!std::is_move_constructible_v<ThreadPool>, "C1 move construction");
static_assert(!std::is_move_assignable_v<ThreadPool>, "C1 move assignment");
static_assert(std::is_constructible_v<ThreadPool, std::size_t>, "C1 constructor");
static_assert(std::is_same_v<
    decltype(std::declval<ThreadPool&>().submit(std::declval<std::function<int()>>())),
    std::future<int>>, "C2 submit returns future<int>");
static_assert(noexcept(std::declval<ThreadPool&>().~ThreadPool()), "C5 destructor noexcept");

void check(bool condition, std::string_view label) {
    if (!condition) {
        std::cerr << label << '\n';
        std::exit(1);
    }
}

void check_constructor() {
    bool rejected = false;
    try {
        ThreadPool pool(0);
    } catch (const std::invalid_argument&) {
        rejected = true;
    } catch (...) {
        check(false, "C1 zero workers threw the wrong exception type");
    }
    check(rejected, "C1 zero workers rejected with invalid_argument");
}

void check_submit_returns_before_completion() {
    ThreadPool pool(1);
    std::promise<void> release;
    auto gate = release.get_future().share();
    auto submitted = std::async(std::launch::async, [&] {
        const auto caller = std::this_thread::get_id();
        return pool.submit([caller, gate] {
            gate.wait();
            return std::this_thread::get_id() == caller ? -1 : 42;
        });
    });
    check(submitted.wait_for(3s) == std::future_status::ready,
          "C2 submit returns while the task is blocked");
    auto result = submitted.get();
    check(result.valid(), "C2 valid future");
    release.set_value();
    check(result.get() == 42, "C2 task runs outside submitting thread and returns 42");
}

void check_workers(std::size_t worker_count) {
    ThreadPool pool(worker_count);
    std::promise<void> release;
    auto gate = release.get_future().share();
    std::vector<std::promise<void>> entered(worker_count);
    std::vector<std::future<int>> running;
    for (std::size_t i = 0; i < worker_count; ++i) {
        running.push_back(pool.submit([&, i] {
            entered[i].set_value();
            gate.wait();
            return static_cast<int>(i);
        }));
        check(running.back().valid(), "C2 gated task future");
    }
    for (auto& entry : entered) {
        const auto status = entry.get_future().wait_for(3s);
        if (status != std::future_status::ready) {
            std::cerr << "worker_count = " << worker_count << '\n';
        }
        check(status == std::future_status::ready, "C2 all requested workers execute concurrently");
    }

    std::promise<void> extra_entered;
    auto extra_started = extra_entered.get_future();
    auto queued = pool.submit([&] {
        extra_entered.set_value();
        return 42;
    });
    check(queued.valid(), "C2 queued task future");
    const auto status = extra_started.wait_for(150ms);
    if (status != std::future_status::timeout) {
        std::cerr << "worker_count = " << worker_count << '\n';
    }
    check(status == std::future_status::timeout, "C2 extra task cannot start while all workers are occupied");
    release.set_value();
    for (std::size_t i = 0; i < worker_count; ++i) {
        check(running[i].get() == static_cast<int>(i), "C2 gated task finishes after release");
    }
    check(queued.get() == 42, "C2 queued task completes when a worker is available");
}

void check_rounds() {
    constexpr int size = 8;
    constexpr int rounds = 3;
    constexpr std::array<int, size> values{
        std::numeric_limits<int>::min(), -128, -8, 0, 1, 42, 65536,
        std::numeric_limits<int>::max()
    };
    // Give each submission its own slot and keep it alive until after the workers join.
    std::array<std::atomic<int>, size * rounds> written{};
    std::array<std::atomic<int>, size * rounds> calls{};
    for (std::size_t slot = 0; slot < calls.size(); ++slot) {
        written[slot].store(1000);
        calls[slot].store(0);
    }
    {
        ThreadPool pool(3);
        for (int round = 0; round < rounds; ++round) {
            std::array<std::future<int>, size> results;
            for (int i = 0; i < size; ++i) {
                const int slot = round * size + i;
                const int value = values[(i + round) % size];
                results[i] = pool.submit([&, slot, value] {
                    ++calls[slot];
                    written[slot].store(value);
                    return value;
                });
            }
            for (int i = 0; i < size; ++i) {
                const int expected = values[(i + round) % size];
                check(results[i].valid() && results[i].get() == expected,
                      "C3 matching result in each round, including INT_MIN and INT_MAX");
                check(written[round * size + i].load() == expected,
                      "C3 read back distinct written data");
            }
        }
    }
    for (const auto& count : calls) {
        check(count.load() == 1, "C3 each submitted task ran exactly once across all rounds");
    }
}

void check_exception() {
    struct TaskError { int code; };
    ThreadPool pool(1);
    std::promise<void> release;
    auto gate = release.get_future().share();
    auto result = pool.submit([gate]() -> int {
        gate.wait();
        throw TaskError{17};
    });
    auto pending = pool.submit([] { return 29; });
    release.set_value();
    check(result.valid(), "C4 failing task still returns a valid future");
    bool propagated = false;
    try {
        result.get();
    } catch (const TaskError& error) {
        propagated = error.code == 17;
    } catch (...) {
    }
    check(propagated, "C4 future rethrows original task exception");
    check(pending.valid() && pending.get() == 29, "C4 an exception does not discard already queued work");
    check(pool.submit([] { return -11; }).get() == -11, "C4 pool survives task exception");
}

void check_idle_destruction() {
    auto destroyed = std::async(std::launch::async, [] { ThreadPool idle(1); });
    check(destroyed.wait_for(3s) == std::future_status::ready,
          "C5 pool with no submissions can be destroyed");
    destroyed.get();
}

void check_drain() {
    std::array<std::future<int>, 16> results;
    {
        ThreadPool pool(1);
        for (std::size_t i = 0; i < results.size(); ++i) {
            results[i] = pool.submit([i] {
                std::this_thread::sleep_for(5ms);
                return static_cast<int>(i);
            });
        }
    }
    for (std::size_t i = 0; i < results.size(); ++i) {
        auto& result = results[i];
        check(result.valid() && result.wait_for(0s) == std::future_status::ready,
              "C5 pending future ready at destruction");
        bool drained = false;
        try {
            drained = result.get() == static_cast<int>(i);
        } catch (const std::future_error&) {
        }
        check(drained, "C5 destructor drains queued work");
    }
}

int main() {
    check_constructor();
    check_submit_returns_before_completion();
    for (std::size_t worker_count : {1, 2, 3}) {
        check_workers(worker_count);
    }
    check_exception();
    check_idle_destruction();
    check_drain();
    check_rounds();
}
