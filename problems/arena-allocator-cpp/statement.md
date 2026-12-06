# 实现简单的 Arena 内存分配器

实现一个固定容量的 Arena。构造时取得一块连续缓冲区，每次分配时从当前偏移向后寻找第一个符合对齐要求的位置，并推进偏移。起始代码已提供缓冲区和偏移字段。

## 接口

- `Arena(std::size_t capacity)` 创建容量为 `capacity` 字节的 Arena。容量可以为 0。Arena 独占缓冲区，禁止复制和移动。
- `void* allocate(std::size_t bytes, std::size_t alignment = alignof(std::max_align_t)) noexcept` 返回一段可读写的原始内存。合法对齐是大于 0 且不超过 `alignof(std::max_align_t)` 的 2 的幂。按实际地址对齐，跳过的填充字节计入容量。
- 请求 0 字节、对齐非法或剩余空间不足时，返回 `nullptr`，偏移保持原值。包括 `SIZE_MAX` 在内的超大请求也要安全失败。
- `void reset() noexcept` 将偏移归零以复用缓冲区。此前返回的指针失效，缓冲区无需清零。Arena 析构时释放整块缓冲区。

例如，从容量为 16 的 Arena 先分配 3 字节（对齐 1），再分配 4 字节（对齐 4）。若起始地址满足 4 字节对齐，第二次分配从偏移 4 开始，剩余 8 字节。

只实现原始内存分配。无需单独释放、自动扩容、管理对象生命周期或支持多线程。分配与重置应为 O(1)。
