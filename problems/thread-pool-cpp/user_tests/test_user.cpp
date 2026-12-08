#include <iostream>
#include "solution.hpp"

int main() {
    ThreadPool pool(2);
    auto answer = pool.submit([] { return 42; });
    if (!answer.valid() || answer.get() != 42) {
        std::cerr << "expected task result 42\n";
        return 1;
    }

    // TODO: 按题面补充一个正常示例和你认为重要的边界检查。
}
