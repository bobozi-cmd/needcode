#pragma once

#include <cstddef>
#include <memory>

class Arena {
public:
    explicit Arena(std::size_t capacity)
        : buffer_(new std::byte[capacity]), capacity_(capacity) {}

    Arena(const Arena&) = delete;
    Arena& operator=(const Arena&) = delete;

    void* allocate(std::size_t bytes,
                   std::size_t alignment = alignof(std::max_align_t)) noexcept {
        // TODO: 校验参数，计算满足对齐的起点，并在成功时更新偏移。
        (void)bytes;
        (void)alignment;
        return nullptr;
    }

    void reset() noexcept {
        // TODO: 恢复初始偏移。
    }

private:
    std::unique_ptr<std::byte[]> buffer_;
    std::size_t capacity_;
    std::size_t offset_ = 0;
};
