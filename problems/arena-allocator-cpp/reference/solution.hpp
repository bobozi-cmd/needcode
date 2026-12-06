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
        if (bytes == 0 || alignment == 0 ||
            alignment > alignof(std::max_align_t) ||
            (alignment & (alignment - 1)) != 0) {
            return nullptr;
        }

        std::size_t remaining = capacity_ - offset_;
        if (bytes > remaining) {
            return nullptr;
        }

        void* start = buffer_.get() + offset_;
        if (std::align(alignment, bytes, start, remaining) == nullptr) {
            return nullptr;
        }

        offset_ = capacity_ - remaining + bytes;
        return start;
    }

    void reset() noexcept {
        offset_ = 0;
    }

private:
    std::unique_ptr<std::byte[]> buffer_;
    std::size_t capacity_;
    std::size_t offset_ = 0;
};
