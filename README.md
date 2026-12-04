# NeedCode Base Images (`code-env`)

Independent Docker base images maintained by **NeedCode** (compatible with `pokeymans` `BaseImageRegistry`), decoupled from `pokeymans`'s own `base-images` branch so NeedCode environments can evolve safely on their own schedule.

## Images

| Name | Description | Seeded From |
| :--- | :--- | :--- |
| `python` | Ubuntu 24.04 + Python 3.12 + CPU profiling (`py-spy`, `gdb`, `strace`) | `pokeymans:ubuntu24-py312` |
| `cpp` | Ubuntu 24.04 + GCC 13 (C++17), Clang, `clangd`, CMake, Ninja, GDB/LLDB, Valgrind | `pokeymans:ubuntu24-cpp17` |
| `cuda` | Ubuntu 24.04 + CUDA 12.8.1 (RTX 50/sm_120) + PyTorch 2.7.1 + Triton + `nsys`/`ncu`/`py-spy` | `pokeymans:ubuntu24-cuda128-llm-py312` |
