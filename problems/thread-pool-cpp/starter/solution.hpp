#pragma once

#include <cstddef>
#include <functional>
#include <future>

class ThreadPool {
public:
    explicit ThreadPool(std::size_t) {}
    ~ThreadPool() noexcept = default;

    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;
    ThreadPool(ThreadPool&&) = delete;
    ThreadPool& operator=(ThreadPool&&) = delete;

    std::future<int> submit(std::function<int()>) {
        // TODO: 实现任务提交。
        return {};
    }
};
