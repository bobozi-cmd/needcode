"""Prompt templates for AI problem authoring, refinement, and progressive hints."""

from __future__ import annotations

import json
import re
from typing import Any

from needcode.exceptions import AIError
from needcode.models.problem import ProblemSpec

AUTHOR_SYSTEM_PROMPT = """\
You are an expert coding problem author for NeedCode, a personal local coding practice platform.
You MUST respond with a single valid JSON object (no surrounding prose) matching this exact schema:
{
  "id": "kebab-case-slug-with-lang-suffix",
  "title": "Human Readable Problem Title",
  "language": "python" or "cpp",
  "difficulty": "easy" | "medium" | "hard",
  "estimated_minutes": 25,
  "tags": ["array", "hash-table"],
  "summary": "One-sentence summary of the problem.",
  "parent_id": null,
  "solution_files": ["solution.py"],
  "user_test_files": ["test_user.py"],
  "build_files": [],
  "env": {
    "base_image": "python",
    "apt": [],
    "pip": []
  },
  "commands": {
    "build": "",
    "user_test": "python3 -m unittest test_user.py -v",
    "verify_test": "python3 -m unittest test_verify.py -v"
  },
  "statement_md": "# Title\\n\\nDetailed problem statement, examples, constraints, and unit-test expectations...",
  "starter_files": {
    "solution.py": "..."
  },
  "user_test_files_content": {
    "test_user.py": "..."
  },
  "verify_test_files_content": {
    "test_verify.py": "..."
  },
  "reference_files": {
    "solution.py": "..."
  },
  "hints": {
    "level1": "High-level direction hint without giving away the solution.",
    "level2": "Key algorithm step and important edge cases to consider.",
    "level3": "Pseudocode outline and suggested unit test cases."
  }
}

Strict engineering rules:
1. For Python: use standard library `unittest` (zero external pip dependencies). Set `build_files: []`. Starter solution MUST raise `NotImplementedError` or return a dummy wrong value so starter FAILS `verify_test`.
2. For C++:
   - Use `env.base_image: "cpp"` with `env.apt: []` (g++-13, clang, clangd, cmake, ninja, GoogleTest `libgtest-dev`/`libgmock-dev`, gdb, valgrind are preinstalled).
   - Standardize on **CMake + GoogleTest (`GTest::gtest_main`)** so users can also manually run `cmake -B build && cmake --build build && ctest --test-dir build --output-on-failure`.
   - Set `solution_files: ["solution.hpp"]`, `user_test_files: ["test_user.cpp"]`, and `build_files: ["CMakeLists.txt"]`.
   - Put `CMakeLists.txt` inside `starter_files` (single source of truth; do NOT duplicate it in `reference_files` or `verify_test_files_content`). `CMakeLists.txt` MUST set C++17, `CMAKE_EXPORT_COMPILE_COMMANDS ON`, call `find_package(GTest REQUIRED)` and `enable_testing()`, and conditionally define `user_tests` (`if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/test_user.cpp")`) and `verify_tests` (`if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/test_verify.cpp")`) linked against `GTest::gtest_main` with `-Wall -Wextra` and `add_test(...)`.
   - Write both `test_user.cpp` and `test_verify.cpp` using `#include <gtest/gtest.h>` and `TEST(...)` macros (no custom `main()`; `GTest::gtest_main` provides `main`).
   - Keep `commands.build: ""` and use isolated out-of-tree `/tmp` build directories in commands so `/workspace` stays clean:
     - `commands.user_test`: `"rm -rf /tmp/nc_build_user && cmake -S . -B /tmp/nc_build_user -DCMAKE_BUILD_TYPE=Release && cmake --build /tmp/nc_build_user --target user_tests && /tmp/nc_build_user/user_tests"`
     - `commands.verify_test`: `"rm -rf /tmp/nc_build_verify && cmake -S . -B /tmp/nc_build_verify -DCMAKE_BUILD_TYPE=Release && cmake --build /tmp/nc_build_verify --target verify_tests && /tmp/nc_build_verify/verify_tests"`
3. `reference_files` MUST pass BOTH `user_test` and `verify_test` 100%.
4. `starter_files` MUST compile cleanly and FAIL `verify_test`.
5. `verify_test_files_content` MUST thoroughly test normal cases, edge cases (empty/min/max/duplicates/negatives), and at least one larger performance/stress sanity case.
"""


def build_generate_messages(
    requirement: str,
    *,
    language: str = "python",
    difficulty: str = "medium",
    estimated_minutes: int = 30,
    parent_problem: ProblemSpec | None = None,
    base_image: str = "python",
) -> list[dict[str, str]]:
    parent_ctx = ""
    if parent_problem is not None:
        stmt = ""
        if parent_problem.statement_path and parent_problem.statement_path.is_file():
            stmt = parent_problem.statement_path.read_text(encoding="utf-8")[:2000]
        parent_ctx = (
            f"\nThis problem should be a variant/follow-up of parent problem `{parent_problem.id}` "
            f"({parent_problem.title}). Set `parent_id` to `{parent_problem.id}`.\n"
            f"Parent statement excerpt:\n{stmt}\n"
        )

    user_prompt = (
        f"Create a coding practice problem matching this request:\n"
        f"- Requirement: {requirement}\n"
        f"- Language: {language}\n"
        f"- Target difficulty: {difficulty}\n"
        f"- Estimated minutes: {estimated_minutes}\n"
        f"- NeedCode code-env base_image (available: python, cpp, cuda): {base_image}\n"
        f"{parent_ctx}\n"
        "Return ONLY the raw JSON object."
    )
    return [
        {"role": "system", "content": AUTHOR_SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]


def build_refine_messages(
    current_payload: dict[str, Any],
    instruction: str,
) -> list[dict[str, str]]:
    user_prompt = (
        "Here is the current NeedCode problem draft JSON:\n"
        f"```json\n{json.dumps(current_payload, ensure_ascii=False, indent=2)}\n```\n\n"
        f"Apply the user's requested revision:\n{instruction}\n\n"
        "Preserve all unchanged parts, keep the exact JSON schema, and return ONLY the updated JSON object."
    )
    return [
        {"role": "system", "content": AUTHOR_SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]


def build_hint_messages(
    problem: ProblemSpec,
    *,
    statement: str,
    level: int,
    user_code: dict[str, str],
    user_tests: dict[str, str],
    reference_code: dict[str, str],
    question: str = "",
) -> list[dict[str, str]]:
    level_directives = {
        1: (
            "Give a Level 1 hint: ONLY high-level direction, intuition, and suggested data structure "
            "or invariant. DO NOT write code or pseudocode."
        ),
        2: (
            "Give a Level 2 hint: key algorithmic steps, time/space complexity target, and tricky "
            "edge cases to watch out for. DO NOT give full solution code."
        ),
        3: (
            "Give a Level 3 review: inspect the user's current code and user-written unit tests. "
            "Point out bugs, complexity issues, and missing edge cases in their unit tests, "
            "without writing the full finished solution."
        ),
        4: (
            "The user explicitly unlocked Level 4 (full walkthrough). Explain the optimal solution "
            "clearly, compare with the user's attempt, and summarize key takeaways."
        ),
    }
    directive = level_directives.get(level, level_directives[1])

    code_block = "\n".join(
        f"### User Solution: {name}\n```\n{content}\n```" for name, content in user_code.items()
    )
    test_block = "\n".join(
        f"### User Unit Tests: {name}\n```\n{content}\n```" for name, content in user_tests.items()
    )
    ref_block = ""
    if level >= 4 and reference_code:
        ref_block = "\n".join(
            f"### Reference Solution: {name}\n```\n{content}\n```"
            for name, content in reference_code.items()
        )

    user_content = (
        f"Problem: {problem.title} ({problem.id}, {problem.language}, {problem.difficulty.value})\n\n"
        f"## Statement\n{statement}\n\n"
        f"{code_block}\n\n{test_block}\n\n{ref_block}\n\n"
        f"User question: {question or '(none, just provide the requested level hint)'}\n\n"
        f"Instruction: {directive}"
    )
    return [
        {
            "role": "system",
            "content": (
                "You are a disciplined coding coach for NeedCode. Respect the requested hint level strictly "
                "so the learner builds real coding skill instead of getting spoiled."
            ),
        },
        {"role": "user", "content": user_content},
    ]


def extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse a JSON object from raw LLM output (stripping markdown fences if present)."""
    text = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    else:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end != -1 and end > start:
            text = text[start : end + 1]
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AIError(f"Failed to parse JSON from AI output: {exc}\nRaw:\n{raw_text[:400]}") from exc
    if not isinstance(parsed, dict):
        raise AIError("AI response JSON root must be an object.")
    return parsed
