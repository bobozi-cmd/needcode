#include <cassert>
#include <cstddef>
#include <iostream>
#include "solution.hpp"

int main() {
    Arena arena(16);
    auto* first = static_cast<std::byte*>(arena.allocate(3, 1));
    auto* second = static_cast<std::byte*>(arena.allocate(4, 1));
    assert(first != nullptr);
    assert(second == first + 3);
    first[2] = std::byte{42};
    second[0] = std::byte{7};
    assert(first[2] == std::byte{42});

    arena.reset();
    assert(arena.allocate(16, 1) == first);
    assert(arena.allocate(1, 1) == nullptr);

    // TODO: 补充更多自测用例：
    // 1. 多档次对齐（2/4/8/alignof(std::max_align_t)）及填充字节计入容量
    // 2. 非法参数（bytes=0、alignment=0、非 2 的幂、超过 max_align_t）且失败不改偏移
    // 3. 超大请求防溢出（SIZE_MAX、SIZE_MAX - 3）及容量为 0 的 Arena
    // 4. reset() 后多轮复用与数据读写无重叠
    std::cout << "User tests passed.\n";
    return 0;
}
