# syntax=docker/dockerfile:1
FROM ubuntu:24.04

ARG DEBIAN_FRONTEND=noninteractive
ARG USERNAME=dev
ARG USER_UID=1000
ARG USER_GID=1000

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

# 1. C++17 compilers (GCC 13 + Clang), clangd language server, CMake/Ninja, GoogleTest/GMock, debuggers, and perf utilities
RUN apt-get update && apt-get install -y --no-install-recommends \
    bash \
    bear \
    build-essential \
    ca-certificates \
    ccache \
    clang \
    clang-format \
    clang-tidy \
    clangd \
    cmake \
    curl \
    g++-13 \
    gcc-13 \
    gdb \
    git \
    htop \
    less \
    libgmock-dev \
    libgtest-dev \
    lldb \
    locales \
    lsof \
    ninja-build \
    openssh-client \
    pkg-config \
    procps \
    strace \
    sudo \
    sysstat \
    unzip \
    valgrind \
    vim \
    zip \
    && locale-gen en_US.UTF-8 \
    && rm -rf /var/lib/apt/lists/*

# 2. System-wide clangd fallback config so C++17 works out of the box even before compile_commands.json exists
RUN mkdir -p /etc/clangd && cat <<'EOF' > /etc/clangd/config.yaml
CompileFlags:
  Add:
    - -std=c++17
    - -Wall
    - -Wextra
Index:
  Background: Build
Diagnostics:
  UnusedIncludes: Strict
EOF

# 3. Pre-create `dev` user (UID 1000, passwordless sudo) for VS Code Dev Mode (`dev.remote_user: dev`).
#    Keep final USER as root so Run Mode Scheme B bootstrap.sh can install apt/pip smoothly.
RUN if id ubuntu >/dev/null 2>&1; then userdel -r ubuntu; fi \
    && groupadd --gid "${USER_GID}" "${USERNAME}" \
    && useradd --uid "${USER_UID}" --gid "${USER_GID}" -m -s /bin/bash "${USERNAME}" \
    && printf '%s ALL=(ALL) NOPASSWD:ALL\n' "${USERNAME}" > /etc/sudoers.d/dev \
    && chmod 0440 /etc/sudoers.d/dev

ENV LANG=en_US.UTF-8 \
    LC_ALL=en_US.UTF-8 \
    CC=/usr/bin/gcc-13 \
    CXX=/usr/bin/g++-13 \
    CMAKE_GENERATOR=Ninja \
    CMAKE_EXPORT_COMPILE_COMMANDS=ON

# 4. Embed Dev Container metadata so VS Code automatically installs clangd & C++17 tooling
LABEL devcontainer.metadata='[{"customizations":{"vscode":{"extensions":["llvm-vs-code-extensions.vscode-clangd","ms-vscode.cmake-tools","vadimcn.vscode-lldb"],"settings":{"clangd.path":"/usr/bin/clangd","clangd.arguments":["--background-index","--clang-tidy","--completion-style=detailed","--header-insertion=iwyu","--compile-commands-dir=${workspaceFolder}/build"],"C_Cpp.intelliSenseEngine":"disabled","cmake.generator":"Ninja","cmake.configureSettings":{"CMAKE_EXPORT_COMPILE_COMMANDS":"ON","CMAKE_CXX_STANDARD":"17"}}}}}]'

WORKDIR /workspace
