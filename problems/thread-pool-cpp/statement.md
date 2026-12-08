# 实现固定大小的线程池

用 C++17 实现以下公开接口。起始代码只给出接口和用于编译的占位实现，成员字段由你设计。

| 编号 | 接口契约 |
| --- | --- |
| C1 | 构造函数 ThreadPool(worker_count) 接受正数。传入 0 时抛出 std::invalid_argument。线程池禁止拷贝与移动，包括构造和赋值。 |
| C2 | submit 接受无参数、返回 int 的任务，并返回 std::future<int>。任务在池的后台线程中执行，调用者可以先拿到 future，再允许任务结束。线程池最多同时执行 worker_count 个任务。有足够任务时，应能同时使用全部 worker。 |
| C3 | 每次提交都要恰好执行一次。future.get() 返回对应任务的结果，包括负数和零。同一个池完成一批任务后，仍能执行后续批次。 |
| C4 | 如果任务抛出异常，future.get() 重新抛出该异常。该异常后，池仍可执行后续任务。 |
| C5 | 析构函数为 noexcept。即使调用者尚未读取 future，析构也要等待已提交的任务全部执行完毕。调用者可以在池析构后读取这些 future。 |

## 示例

创建 ThreadPool pool(2)，调用 pool.submit([] { return 42; })。返回的 future.get() 得到 42。
