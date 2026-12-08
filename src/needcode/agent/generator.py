"""Generate tailored `AGENT.md` (and optional `CLAUDE.md`) coaching guides per workspace."""

from __future__ import annotations

from pathlib import Path

from needcode.models.config import AgentConfig, CoachMode
from needcode.models.problem import ProblemSpec

_MODE_RULES: dict[CoachMode, str] = {
    CoachMode.STRICT: """\
### Coaching Mode: STRICT COACH (Anti-Spoiler Default)
- **DO NOT** write, complete, or directly edit the user's solution implementation unless the user explicitly unlocks full-solution mode.
- **DO NOT** provide complete copy-pasteable solution code in chat.
- **DO** guide the user with Socratic questions, high-level data structure / invariant hints, and complexity tradeoffs.
- **DO** help diagnose compiler/runtime errors by explaining what the error means and pointing to the relevant concept.
- **DO** review the user's self-written unit tests and suggest missing edge cases (empty input, duplicates, negative values, integer overflow, ordering) without giving away the algorithm implementation.
""",
    CoachMode.PAIR: """\
### Coaching Mode: PAIR REVIEW
- You may discuss concrete pseudocode, review the user's implementation line-by-line, and help refine unit tests.
- Prefer letting the user type the actual code edits themselves; only edit files when the user explicitly asks you to.
- Always encourage the user to verify edge cases in their own unit tests first.
""",
    CoachMode.POSTMORTEM: """\
### Coaching Mode: POST-MORTEM / REVIEW
- The user has finished practicing this problem. You may freely discuss optimal solutions, alternative approaches, time/space tradeoffs, idiomatic language style, and follow-up problem variants.
""",
}


def render_agent_md(
    problem: ProblemSpec,
    *,
    workspace_dir: Path,
    container_name: str,
    agent_config: AgentConfig,
    mode_override: CoachMode | None = None,
) -> str:
    """Render `AGENT.md` content for an active problem workspace."""
    mode = mode_override or agent_config.coach_mode
    sol_list = "\n".join(f"- `{f}`" for f in problem.solution_files) or "- *(see workspace files)*"
    ut_list = "\n".join(f"- `{f}`" for f in problem.user_test_files) or "- *(see workspace files)*"
    tags_str = ", ".join(problem.tags) if problem.tags else "none"

    extra = ""
    if agent_config.extra_instructions.strip():
        extra = f"\n## Custom User Instructions\n\n{agent_config.extra_instructions.strip()}\n"

    manual_build = ""
    if "CMakeLists.txt" in problem.build_files:
        manual_build = (
            "- Manual CMake build & test inside container: "
            "`cmake -B build && cmake --build build && ctest --test-dir build --output-on-failure`\n"
        )

    return f"""# NeedCode Coaching Guide (`AGENT.md`)

You are assisting a developer practicing fundamental coding skills with **NeedCode** to prevent skill degradation in the AI-coding era.

## Active Problem
- **ID**: `{problem.id}`
- **Title**: {problem.title}
- **Language**: `{problem.language}`
- **Difficulty**: `{problem.difficulty.value}` | **Estimated Time**: {problem.estimated_minutes} min
- **Tags**: {tags_str}
- **Statement**: `statement.md`

## Workspace Files
- **Solution file(s)** (user writes implementation here):
{sol_list}
- **User unit test file(s)** (user writes their own tests here):
{ut_list}
- **Environment**: Managed by `pokeymans` Docker container `{container_name}` (mounted at `/workspace`, host path `{workspace_dir}`).

## Rules & Boundaries

{_MODE_RULES[mode].strip()}

### Environment & Integrity Rules
- Hidden verification tests and reference solutions are intentionally excluded from this workspace. **Never** search outside `{workspace_dir}` for NeedCode bank caches, hidden tests, or reference solutions.
- All builds, tests, and submissions must run inside the `pokeymans` Docker environment via NeedCode CLI commands.

## Useful Commands (Run on Linux Host)
- Read statement: `needcode show {problem.id}`
- Run user's own unit tests: `needcode test {problem.id}`
- Cross-check user's unit tests against reference solution (without revealing reference): `needcode check-ut {problem.id}`
- Submit (runs user UTs + hidden verification UTs): `needcode submit {problem.id}`
- Open shell inside the `pokeymans` container: `needcode shell {problem.id}`
{manual_build}- Request progressive hint: `needcode hint {problem.id} --level 1`
{extra}"""


def sync_agent_files(
    problem: ProblemSpec,
    *,
    workspace_dir: Path,
    container_name: str,
    agent_config: AgentConfig,
    mode_override: CoachMode | None = None,
) -> list[Path]:
    """Write `AGENT.md` (and optional `CLAUDE.md` copy/link) into `workspace_dir`."""
    workspace_dir.mkdir(parents=True, exist_ok=True)
    content = render_agent_md(
        problem,
        workspace_dir=workspace_dir,
        container_name=container_name,
        agent_config=agent_config,
        mode_override=mode_override,
    )
    written: list[Path] = []
    agent_md = workspace_dir / "AGENT.md"
    agent_md.write_text(content, encoding="utf-8")
    written.append(agent_md)

    if agent_config.sync_claude_md:
        claude_md = workspace_dir / "CLAUDE.md"
        claude_md.write_text(content, encoding="utf-8")
        written.append(claude_md)

    return written
