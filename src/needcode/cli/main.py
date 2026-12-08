"""NeedCode Typer + Rich CLI covering all 5 modules:
1. bank    - Problem Bank (sync, list, show, sources)
2. author  - Problem Authoring (generate, new, list, show, refine, edit, verify, publish)
3. practice top-level commands - start, show, shell, test, check-ut, submit, hint, stop
4. history & tracking - status, history (list/show/diff), resume, redo, variants
5. settings - config (init/show/set), doctor, ai test, agent sync
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Optional

import typer
import yaml
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from needcode import __version__
from needcode.ai.client import AIClient
from needcode.config.store import ConfigStore
from needcode.exceptions import NeedCodeError
from needcode.models.config import CoachMode
from needcode.models.practice import PracticeStatus
from needcode.paths import get_paths
from needcode.qbank.publisher import remove_problem_from_dir, remove_problem_from_git_repo
from needcode.qbank.registry import QBankManager
from needcode.runtime.pokey_runner import PokeyRunner
from needcode.services.author import AuthorService
from needcode.services.practice import PracticeService
from needcode.store.db import PracticeStore

console = Console()
err_console = Console(stderr=True)

app = typer.Typer(
    name="needcode",
    help="Personal local coding practice & problem management CLI powered by pokeymans.",
    no_args_is_help=True,
    add_completion=False,
)

bank_app = typer.Typer(help="Problem Bank: sync, search, filter, and manage QBank sources.", no_args_is_help=True)
author_app = typer.Typer(help="Problem Authoring: AI generate, edit, verify, and publish problems.", no_args_is_help=True)
history_app = typer.Typer(help="Practice History: view submissions and code diffs.", no_args_is_help=True)
config_app = typer.Typer(help="Settings: configure Docker/pokeymans, AI API, and AGENT.md.", no_args_is_help=True)
ai_app = typer.Typer(help="AI API utilities.", no_args_is_help=True)
agent_app = typer.Typer(help="External AI agent coaching file (AGENT.md) management.", no_args_is_help=True)
env_app = typer.Typer(help="NeedCode base images (code-env branch: python, cpp, cuda).", no_args_is_help=True)

app.add_typer(bank_app, name="bank")
app.add_typer(author_app, name="author")
app.add_typer(history_app, name="history")
app.add_typer(config_app, name="config")
app.add_typer(ai_app, name="ai")
app.add_typer(agent_app, name="agent")
app.add_typer(env_app, name="env")


def _format_duration(seconds: int) -> str:
    mins, secs = divmod(max(0, seconds), 60)
    hours, mins = divmod(mins, 60)
    if hours:
        return f"{hours}h {mins:02d}m {secs:02d}s"
    return f"{mins}m {secs:02d}s"


def _status_badge(status: PracticeStatus) -> str:
    if status == PracticeStatus.SOLVED:
        return "[green]solved[/green]"
    if status == PracticeStatus.DRAFT:
        return "[yellow]draft[/yellow]"
    return "[dim]todo[/dim]"


def _diff_badge(diff: str) -> str:
    colors = {"easy": "green", "medium": "yellow", "hard": "red"}
    color = colors.get(diff.lower(), "white")
    return f"[{color}]{diff}[/{color}]"


def _mask_secret(val: str) -> str:
    if not val:
        return "<not set>"
    if len(val) <= 8:
        return "****"
    return f"{val[:4]}...{val[-4:]}"


def _handle_error(exc: NeedCodeError) -> None:
    err_console.print(f"[bold red]Error:[/bold red] {exc}")
    raise typer.Exit(code=1)


@app.callback(invoke_without_command=True)
def root_callback(
    version: bool = typer.Option(False, "--version", "-V", help="Show NeedCode version and exit."),
) -> None:
    if version:
        console.print(f"needcode {__version__}")
        raise typer.Exit()


# ============================================================================
# 1. Problem Bank (`needcode bank ...`)
# ============================================================================


@bank_app.command("sync")
def bank_sync(
    source: Optional[str] = typer.Option(None, "--source", "-s", help="Sync only a specific source name."),
) -> None:
    """Sync configured QBank git repositories/branches (default: official QBank branch)."""
    try:
        cfg = ConfigStore().load()
        mgr = QBankManager(cfg)
        results = mgr.sync_all(source_name=source)
    except NeedCodeError as exc:
        _handle_error(exc)

    if not results:
        console.print("[yellow]No enabled QBank sources configured.[/yellow]")
        return

    table = Table(title="QBank Sync Results")
    table.add_column("Source", style="cyan")
    table.add_column("Problems", justify="right", style="green")
    table.add_column("Cache Directory", style="dim")
    for name, cache_dir, count in results:
        table.add_row(name, str(count), str(cache_dir))
    console.print(table)


@bank_app.command("list")
def bank_list(
    search: Optional[str] = typer.Option(None, "--search", "-q", help="Search in ID, title, summary, or tags."),
    difficulty: Optional[str] = typer.Option(None, "--difficulty", "-d", help="Filter: easy | medium | hard."),
    language: Optional[str] = typer.Option(None, "--lang", "-l", help="Filter by language (e.g. python, cpp)."),
    tag: Optional[str] = typer.Option(None, "--tag", "-t", help="Filter by tag."),
    status: Optional[str] = typer.Option(None, "--status", help="Filter by practice status: todo | draft | solved."),
    source: Optional[str] = typer.Option(None, "--source", "-s", help="Filter by source name (e.g. official, local)."),
) -> None:
    """Search and filter problems in the Problem Bank."""
    try:
        cfg = ConfigStore().load()
        mgr = QBankManager(cfg)
        store = PracticeStore()
        problems = mgr.list_problems(
            search=search,
            difficulty=difficulty,
            language=language,
            tag=tag,
            source=source,
            auto_sync=False,
        )
        statuses = store.status_map()
    except NeedCodeError as exc:
        _handle_error(exc)

    if status:
        wanted = status.strip().lower()
        problems = [
            p for p in problems if statuses.get(p.id, PracticeStatus.TODO).value == wanted
        ]

    if not problems:
        console.print(
            "[yellow]No problems matched.[/yellow] "
            "If you haven't synced the QBank yet, run [bold]needcode bank sync[/bold]."
        )
        return

    table = Table(title=f"NeedCode Problem Bank ({len(problems)})")
    table.add_column("ID", style="bold cyan", no_wrap=True)
    table.add_column("Title")
    table.add_column("Lang", style="magenta")
    table.add_column("Diff")
    table.add_column("Est", justify="right")
    table.add_column("Tags", style="dim")
    table.add_column("Status")
    table.add_column("Source", style="dim")

    for p in problems:
        st = statuses.get(p.id, PracticeStatus.TODO)
        table.add_row(
            p.id,
            p.title,
            p.language,
            _diff_badge(p.difficulty.value),
            f"{p.estimated_minutes}m",
            ", ".join(p.tags[:4]),
            _status_badge(st),
            p.source,
        )
    console.print(table)


@bank_app.command("show")
def bank_show(problem_id: str) -> None:
    """Show metadata, environment spec, variants, and statement for a problem."""
    try:
        cfg = ConfigStore().load()
        mgr = QBankManager(cfg)
        store = PracticeStore()
        p = mgr.get_problem(problem_id)
        parent, siblings, children = mgr.get_variants(problem_id)
        st = store.status_map().get(p.id, PracticeStatus.TODO)
    except NeedCodeError as exc:
        _handle_error(exc)

    meta_lines = [
        f"[bold]Title:[/bold] {p.title} (`{p.id}`)",
        f"[bold]Language:[/bold] {p.language}  |  [bold]Difficulty:[/bold] {_diff_badge(p.difficulty.value)}  |  "
        f"[bold]Est. Time:[/bold] {p.estimated_minutes} min  |  [bold]Status:[/bold] {_status_badge(st)}",
        f"[bold]Tags:[/bold] {', '.join(p.tags) or '-'}  |  [bold]Source:[/bold] {p.source}",
        f"[bold]pokeymans Env:[/bold] base={p.env.base_image}, apt={p.env.apt}, pip={p.env.pip}",
        f"[bold]Solution Files:[/bold] {', '.join(p.solution_files)}  |  [bold]User UT Files:[/bold] {', '.join(p.user_test_files)}",
    ]
    if parent:
        meta_lines.append(f"[bold]Parent Problem:[/bold] {parent.id} ({parent.title})")
    if siblings:
        meta_lines.append(f"[bold]Sibling Variants:[/bold] {', '.join(s.id for s in siblings)}")
    if children:
        meta_lines.append(f"[bold]Child Variants:[/bold] {', '.join(c.id for c in children)}")

    console.print(Panel("\n".join(meta_lines), title="Problem Info", border_style="cyan"))
    if p.statement_path and p.statement_path.is_file():
        console.print(Markdown(p.statement_path.read_text(encoding="utf-8")))


@bank_app.command("sources")
def bank_sources() -> None:
    """List configured QBank git sources and cache status."""
    cfg = ConfigStore().load()
    mgr = QBankManager(cfg)
    table = Table(title="Configured QBank Sources")
    table.add_column("Name", style="cyan")
    table.add_column("URL")
    table.add_column("Branch", style="magenta")
    table.add_column("Enabled")
    table.add_column("Cached")

    for src in cfg.qbank_sources:
        reg = next((r for r in mgr.registries() if r.source.name == src.name), None)
        synced = "[green]yes[/green]" if (reg and reg.is_synced()) else "[yellow]no[/yellow]"
        table.add_row(src.name, src.url, src.branch, str(src.enabled), synced)
    local_dir = get_paths().local_qbank_dir
    table.add_row("local", str(local_dir), "(local)", "True", "[green]yes[/green]")
    console.print(table)


@bank_app.command("add-source")
def bank_add_source(
    name: str = typer.Argument(..., help="Short unique name for this QBank source."),
    url: str = typer.Argument(..., help="Git URL or local git path."),
    branch: str = typer.Option("QBank", "--branch", "-b", help="Git branch name containing catalog.yaml & problems/."),
) -> None:
    """Register or update a custom QBank git repository + branch."""
    try:
        ConfigStore().add_qbank_source(name, url, branch)
    except NeedCodeError as exc:
        _handle_error(exc)
    console.print(f"[green]Saved QBank source[/green] `{name}` -> `{url}` (branch `{branch}`).")
    console.print("Run [bold]needcode bank sync[/bold] to fetch problems.")


@bank_app.command("remove-source")
def bank_remove_source(name: str) -> None:
    """Remove a configured QBank git source."""
    try:
        ConfigStore().remove_qbank_source(name)
    except NeedCodeError as exc:
        _handle_error(exc)
    console.print(f"[green]Removed QBank source[/green] `{name}`.")


@bank_app.command("remove")
def bank_remove(
    problem_id: str = typer.Argument(..., help="Problem ID to remove."),
    repo: Optional[Path] = typer.Option(
        None,
        "--repo",
        help="Optional local git checkout/worktree directory on the target QBank branch.",
    ),
    branch: str = typer.Option("QBank", "--branch", "-b", help="Target git branch when using --repo."),
    push: bool = typer.Option(False, "--push", help="Push commit to origin/<branch> when using --repo."),
) -> None:
    """Remove a problem from local QBank or a git QBank checkout and rebuild catalog.yaml."""
    try:
        if repo is not None:
            removed, sha = remove_problem_from_git_repo(
                problem_id,
                repo.expanduser().resolve(),
                branch=branch,
                push=push,
            )
            console.print(
                f"[green]Removed[/green] `{problem_id}` from git QBank `{removed}` (commit `{sha}`)."
            )
        else:
            removed = remove_problem_from_dir(
                problem_id,
                get_paths().local_qbank_dir,
                branch="local",
            )
            console.print(f"[green]Removed[/green] `{problem_id}` from local QBank: `{removed}`.")
    except NeedCodeError as exc:
        _handle_error(exc)


# ============================================================================
# 2. Problem Authoring (`needcode author ...`)
# ============================================================================


@author_app.command("new")
def author_new(
    problem_id: str = typer.Argument(..., help="Slug ID for the new draft (e.g. lru-cache-cpp)."),
    language: str = typer.Option("python", "--lang", "-l", help="Language template: python | cpp."),
    title: Optional[str] = typer.Option(None, "--title", help="Human-readable problem title."),
    difficulty: str = typer.Option("easy", "--difficulty", "-d", help="Difficulty: easy | medium | hard."),
    estimated_minutes: int = typer.Option(25, "--time", "-t", help="Estimated minutes."),
    parent_id: Optional[str] = typer.Option(None, "--parent", help="Optional parent problem ID for variants."),
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite existing draft."),
) -> None:
    """Create a manual problem draft from built-in template."""
    try:
        spec = AuthorService().create_manual_draft(
            problem_id,
            language=language,
            title=title,
            difficulty=difficulty,
            estimated_minutes=estimated_minutes,
            parent_id=parent_id,
            force=force,
        )
    except NeedCodeError as exc:
        _handle_error(exc)
    console.print(f"[green]Created draft[/green] `{spec.id}` at `{spec.root_dir}`")
    console.print(f"Edit files, then verify with: [bold]needcode author verify {spec.id}[/bold]")


@author_app.command("generate")
def author_generate(
    requirement: str = typer.Argument(..., help="Describe what you want to practice."),
    language: str = typer.Option("python", "--lang", "-l", help="Target language (python, cpp)."),
    difficulty: str = typer.Option("medium", "--difficulty", "-d", help="Target difficulty: easy | medium | hard."),
    estimated_minutes: int = typer.Option(30, "--time", "-t", help="Estimated practice duration in minutes."),
    parent_id: Optional[str] = typer.Option(None, "--parent", help="Base on an existing problem as a variant."),
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite if draft ID already exists."),
) -> None:
    """Generate a complete problem draft (statement, starter, user UTs, verify UTs, reference) via AI."""
    try:
        with console.status("Generating problem draft with AI..."):
            spec = AuthorService().generate_draft(
                requirement,
                language=language,
                difficulty=difficulty,
                estimated_minutes=estimated_minutes,
                parent_id=parent_id,
                force=force,
            )
    except NeedCodeError as exc:
        _handle_error(exc)
    console.print(f"[green]Generated AI draft[/green] `{spec.id}` ({spec.title}) at `{spec.root_dir}`")
    console.print(
        f"Next steps:\n"
        f"  1. Review:  [bold]needcode author show {spec.id}[/bold]\n"
        f"  2. Revise:  [bold]needcode author refine {spec.id} \"...\"[/bold] or edit files directly\n"
        f"  3. Verify:  [bold]needcode author verify {spec.id}[/bold]\n"
        f"  4. Publish: [bold]needcode author publish {spec.id}[/bold]"
    )


@author_app.command("list")
def author_list() -> None:
    """List local authoring drafts and their verification status."""
    drafts = AuthorService().list_drafts()
    if not drafts:
        console.print("[yellow]No authoring drafts found.[/yellow]")
        return
    table = Table(title="Authoring Drafts")
    table.add_column("ID", style="cyan")
    table.add_column("Title")
    table.add_column("Lang", style="magenta")
    table.add_column("Diff")
    table.add_column("Verified")
    table.add_column("Path", style="dim")
    for spec, verified in drafts:
        v_badge = "[green]PASS[/green]" if verified else "[yellow]unverified[/yellow]"
        table.add_row(
            spec.id,
            spec.title,
            spec.language,
            _diff_badge(spec.difficulty.value),
            v_badge,
            str(spec.root_dir),
        )
    console.print(table)


@author_app.command("show")
def author_show(draft_id: str) -> None:
    """Inspect a draft's metadata, files, and statement."""
    try:
        svc = AuthorService()
        spec = svc.get_draft(draft_id)
        verified = svc.is_verified(spec.id)
    except NeedCodeError as exc:
        _handle_error(exc)

    assert spec.root_dir is not None
    files = sorted(
        str(p.relative_to(spec.root_dir))
        for p in spec.root_dir.rglob("*")
        if p.is_file() and p.name != ".verification.json"
    )
    info = (
        f"[bold]ID:[/bold] {spec.id}  |  [bold]Title:[/bold] {spec.title}\n"
        f"[bold]Lang:[/bold] {spec.language}  |  [bold]Diff:[/bold] {_diff_badge(spec.difficulty.value)}  |  "
        f"[bold]Est:[/bold] {spec.estimated_minutes}m  |  [bold]Verified:[/bold] "
        f"{'[green]YES[/green]' if verified else '[yellow]NO[/yellow]'}\n"
        f"[bold]Tags:[/bold] {', '.join(spec.tags) or '-'}\n"
        f"[bold]Directory:[/bold] {spec.root_dir}\n"
        f"[bold]Files:[/bold] {', '.join(files)}"
    )
    console.print(Panel(info, title="Author Draft", border_style="cyan"))
    if spec.statement_path and spec.statement_path.is_file():
        console.print(Markdown(spec.statement_path.read_text(encoding="utf-8")))


@author_app.command("refine")
def author_refine(
    draft_id: str,
    instruction: str = typer.Argument(..., help="Revision instruction for AI (e.g. strengthen edge-case UTs)."),
) -> None:
    """Use AI to revise an existing draft based on your evaluation."""
    try:
        with console.status(f"Refining draft `{draft_id}` with AI..."):
            spec = AuthorService().refine_draft(draft_id, instruction)
    except NeedCodeError as exc:
        _handle_error(exc)
    console.print(f"[green]Updated draft[/green] `{spec.id}` at `{spec.root_dir}`.")
    console.print(f"Re-verify with: [bold]needcode author verify {spec.id}[/bold]")


@author_app.command("edit")
def author_edit(
    draft_id: str,
    rel_file: str = typer.Argument("statement.md", help="Relative file inside draft (e.g. problem.yaml, statement.md)."),
) -> None:
    """Open a draft file in $EDITOR (or print its path if $EDITOR is unset)."""
    try:
        spec = AuthorService().get_draft(draft_id)
    except NeedCodeError as exc:
        _handle_error(exc)
    assert spec.root_dir is not None
    target = spec.root_dir / rel_file
    if not target.is_file():
        err_console.print(f"[red]File not found:[/red] {target}")
        raise typer.Exit(code=1)
    editor = os.environ.get("EDITOR") or os.environ.get("VISUAL")
    if not editor:
        console.print(f"$EDITOR is not set. Edit directly at: [bold]{target}[/bold]")
        return
    subprocess.run([editor, str(target)], check=False)


@author_app.command("verify")
def author_verify(draft_id: str) -> None:
    """Validate draft inside an isolated pokeymans container (starter fails, reference passes all UTs)."""
    try:
        with console.status(f"Verifying draft `{draft_id}` in pokeymans container..."):
            report = AuthorService().verify_draft(draft_id)
    except NeedCodeError as exc:
        _handle_error(exc)

    table = Table(title=f"Draft Verification: {report.draft_id}")
    table.add_column("Check")
    table.add_column("Expected")
    table.add_column("Result")
    table.add_column("Duration", justify="right")

    table.add_row(
        "starter + verify_tests",
        "FAIL",
        "[green]OK (failed as expected)[/green]" if report.starter_fails_verify else "[red]BAD (starter passed!)[/red]",
        f"{report.starter_result.duration_seconds:.2f}s",
    )
    table.add_row(
        "reference + verify_tests",
        "PASS",
        "[green]PASS[/green]" if report.reference_passes_verify else "[red]FAIL[/red]",
        f"{report.reference_verify_result.duration_seconds:.2f}s",
    )
    table.add_row(
        "reference + user_tests",
        "PASS",
        "[green]PASS[/green]" if report.reference_passes_user_tests else "[red]FAIL[/red]",
        f"{report.reference_user_result.duration_seconds:.2f}s",
    )
    console.print(table)

    if not report.reference_passes_verify:
        console.print(Panel(report.reference_verify_result.combined_output or "(no output)", title="reference + verify_tests output", border_style="red"))
    if not report.reference_passes_user_tests:
        console.print(Panel(report.reference_user_result.combined_output or "(no output)", title="reference + user_tests output", border_style="red"))

    if report.passed:
        console.print(f"[bold green]Verification PASSED.[/bold green] Ready to run: [bold]needcode author publish {report.draft_id}[/bold]")
    else:
        err_console.print("[bold red]Verification FAILED.[/bold red] Fix the draft and verify again.")
        raise typer.Exit(code=1)


@author_app.command("publish")
def author_publish(
    draft_id: str,
    repo: Optional[Path] = typer.Option(
        None,
        "--repo",
        help="Optional local git checkout/worktree directory on the target QBank branch.",
    ),
    branch: str = typer.Option("QBank", "--branch", "-b", help="Target git branch when using --repo."),
    push: bool = typer.Option(False, "--push", help="Push commit to origin/<branch> when using --repo."),
    skip_verify: bool = typer.Option(False, "--skip-verify", help="Allow publishing without running `author verify`."),
) -> None:
    """Publish a verified draft to local QBank or a git QBank checkout."""
    try:
        dest, sha = AuthorService().publish_draft(
            draft_id,
            git_repo_dir=repo,
            branch=branch,
            push=push,
            skip_verify_check=skip_verify,
        )
    except NeedCodeError as exc:
        _handle_error(exc)
    if sha:
        console.print(f"[green]Published[/green] `{draft_id}` to git repo `{dest}` (commit `{sha}`).")
    else:
        console.print(f"[green]Published[/green] `{draft_id}` to local QBank: `{dest}`.")


@author_app.command("delete")
def author_delete(
    draft_id: str = typer.Argument(..., help="Draft ID to delete from local drafts."),
) -> None:
    """Delete a local authoring draft."""
    try:
        removed = AuthorService().delete_draft(draft_id)
    except NeedCodeError as exc:
        _handle_error(exc)
    console.print(f"[green]Deleted draft[/green] `{draft_id}` ({removed}).")


# ============================================================================
# 3. Practice Commands (`start`, `show`, `shell`, `test`, `check-ut`, `submit`, `hint`, `stop`)
# ============================================================================


@app.command("start")
def cmd_start(
    problem_id: str = typer.Argument(..., help="Problem ID from `needcode bank list`."),
    fresh: bool = typer.Option(False, "--fresh", help="Reset workspace files back to starter code."),
    no_container: bool = typer.Option(False, "--no-container", help="Prepare workspace & pokey.yaml without starting Docker."),
    recreate: bool = typer.Option(False, "--recreate", help="Force recreate the pokeymans container."),
) -> None:
    """Prepare problem workspace, generate AGENT.md, and start pokeymans container."""
    try:
        with console.status(f"Preparing `{problem_id}` and starting pokeymans environment..."):
            problem, draft = PracticeService().start(
                problem_id,
                fresh=fresh,
                start_container=not no_container,
                recreate_container=recreate,
            )
    except NeedCodeError as exc:
        _handle_error(exc)

    panel_body = (
        f"[bold]Problem:[/bold] {problem.title} (`{problem.id}`)\n"
        f"[bold]Language:[/bold] {problem.language}  |  [bold]Difficulty:[/bold] {_diff_badge(problem.difficulty.value)}  |  "
        f"[bold]Est. Time:[/bold] {problem.estimated_minutes} min\n"
        f"[bold]Workspace (host):[/bold] [cyan]{draft.workspace_dir}[/cyan]\n"
        f"[bold]Container:[/bold] [magenta]{draft.container_name}[/magenta] (mounted at `/workspace`)\n"
        f"[bold]Solution files:[/bold] {', '.join(problem.solution_files)}\n"
        f"[bold]User UT files:[/bold] {', '.join(problem.user_test_files)}\n"
        f"[bold]AGENT.md:[/bold] {draft.workspace_dir / 'AGENT.md'}\n\n"
        "Code anywhere (host IDE, inside container via `needcode shell`, or paste files), then:\n"
        f"  • Read statement: [bold]needcode show {problem.id}[/bold]\n"
        f"  • Run your UTs:   [bold]needcode test[/bold]\n"
        f"  • Check your UTs: [bold]needcode check-ut[/bold]\n"
        f"  • Submit & judge: [bold]needcode submit[/bold]\n"
        f"  • Request hint:   [bold]needcode hint --level 1[/bold]"
    )
    console.print(Panel(panel_body, title="NeedCode Practice Ready", border_style="green"))


@app.command("show")
def cmd_show(
    problem_id: Optional[str] = typer.Argument(None, help="Problem ID (defaults to active problem)."),
) -> None:
    """Display the problem statement in the terminal."""
    try:
        svc = PracticeService()
        pid = svc.resolve_problem_id(problem_id)
        p = svc.bank.get_problem(pid)
    except NeedCodeError as exc:
        _handle_error(exc)

    if p.statement_path and p.statement_path.is_file():
        console.print(Markdown(p.statement_path.read_text(encoding="utf-8")))
    else:
        console.print(f"[yellow]No statement.md found for {p.id}.[/yellow]")


@app.command("shell")
def cmd_shell(
    problem_id: Optional[str] = typer.Argument(None, help="Problem ID (defaults to active problem)."),
) -> None:
    """Open an interactive bash shell inside the problem's pokeymans container."""
    try:
        code = PracticeService().open_shell(problem_id)
    except NeedCodeError as exc:
        _handle_error(exc)
    raise typer.Exit(code=code)


@app.command("test")
def cmd_test(
    problem_id: Optional[str] = typer.Argument(None, help="Problem ID (defaults to active problem)."),
) -> None:
    """Run your own unit tests (user_tests) inside the pokeymans container."""
    try:
        with console.status("Running your unit tests in pokeymans container..."):
            problem, _, res = PracticeService().run_user_tests(problem_id)
    except NeedCodeError as exc:
        _handle_error(exc)

    style = "green" if res.passed else "red"
    status_str = "PASS" if res.passed else f"FAIL (exit={res.exit_code})"
    console.print(
        Panel(
            res.combined_output or "(no output)",
            title=f"User UT ({problem.id}) — {status_str} ({res.duration_seconds:.2f}s)",
            border_style=style,
        )
    )
    if not res.passed:
        raise typer.Exit(code=1)


@app.command("check-ut")
def cmd_check_ut(
    problem_id: Optional[str] = typer.Argument(None, help="Problem ID (defaults to active problem)."),
) -> None:
    """Cross-check your own unit tests against the hidden reference solution."""
    try:
        with console.status("Cross-checking your unit tests against hidden reference..."):
            problem, _, res = PracticeService().check_user_tests(problem_id)
    except NeedCodeError as exc:
        _handle_error(exc)

    style = "green" if res.passed else "red"
    status_str = "VALID (passed reference)" if res.passed else "MISMATCH (failed reference)"
    console.print(
        Panel(
            res.combined_output or "(no output)",
            title=f"Check User UT ({problem.id}) — {status_str} ({res.duration_seconds:.2f}s)",
            border_style=style,
        )
    )
    if not res.passed:
        raise typer.Exit(code=1)


@app.command("submit")
def cmd_submit(
    problem_id: Optional[str] = typer.Argument(None, help="Problem ID (defaults to active problem)."),
    notes: str = typer.Option("", "--notes", "-m", help="Optional notes saved with this submission."),
) -> None:
    """Run BOTH your UTs and hidden AI/official verification UTs inside pokeymans, and record submission."""
    try:
        with console.status("Running user UTs + hidden verification UTs in pokeymans container..."):
            problem, rec, user_res, verify_res = PracticeService().submit(problem_id, notes=notes)
    except NeedCodeError as exc:
        _handle_error(exc)

    console.print(
        Panel(
            user_res.combined_output or "(no output)",
            title=f"1/2 User UT — {'PASS' if user_res.passed else 'FAIL'} ({user_res.duration_seconds:.2f}s)",
            border_style="green" if user_res.passed else "red",
        )
    )
    console.print(
        Panel(
            verify_res.combined_output or "(no output)",
            title=f"2/2 Verification UT — {'PASS' if verify_res.passed else 'FAIL'} ({verify_res.duration_seconds:.2f}s)",
            border_style="green" if verify_res.passed else "red",
        )
    )

    if rec.overall_passed:
        console.print(
            f"[bold green]ACCEPTED![/bold green] Submission [bold]#{rec.id}[/bold] for `{problem.id}` "
            f"(attempt #{rec.attempt_number}, elapsed {_format_duration(rec.elapsed_seconds)})."
        )
    else:
        err_console.print(
            f"[bold red]NOT ACCEPTED.[/bold red] Submission [bold]#{rec.id}[/bold] saved to history."
        )
        raise typer.Exit(code=1)


@app.command("hint")
def cmd_hint(
    problem_id: Optional[str] = typer.Argument(None, help="Problem ID (defaults to active problem)."),
    level: int = typer.Option(1, "--level", "-l", min=1, max=4, help="Hint level: 1=direction, 2=steps/edges, 3=review, 4=full solution."),
    question: str = typer.Option("", "--question", "-q", help="Optional specific question for AI coach."),
    ai: bool = typer.Option(False, "--ai", help="Prefer live AI API even when static hints exist."),
) -> None:
    """Request a progressive anti-spoiler hint (L1–L4)."""
    try:
        with console.status(f"Fetching Level {level} hint..."):
            source_label, content = PracticeService().get_hint(
                problem_id, level=level, question=question, prefer_ai=ai
            )
    except NeedCodeError as exc:
        _handle_error(exc)

    console.print(
        Panel(
            Markdown(content),
            title=f"Hint Level {level} ({source_label})",
            border_style="blue",
        )
    )


@app.command("stop")
def cmd_stop(
    problem_id: Optional[str] = typer.Argument(None, help="Problem ID (defaults to active problem)."),
    all_containers: bool = typer.Option(False, "--all", "-a", help="Stop all NeedCode pokeymans containers."),
) -> None:
    """Stop and remove pokeymans container(s) while preserving workspace drafts."""
    try:
        removed = PracticeService().stop(problem_id, all_containers=all_containers)
    except NeedCodeError as exc:
        _handle_error(exc)
    if removed:
        console.print(f"[green]Stopped container(s):[/green] {', '.join(removed)}")
    else:
        console.print("[yellow]No running container needed stopping.[/yellow]")


@app.command("clean")
def cmd_clean(
    problem_id: Optional[str] = typer.Argument(None, help="Problem ID to clean (defaults to active problem)."),
    purge_history: bool = typer.Option(
        False,
        "--purge-history",
        help="Also delete all submission records and saved snapshots for this problem.",
    ),
) -> None:
    """Stop container, delete practice workspace, clear draft state (optionally purge submission history)."""
    try:
        res = PracticeService().clean(problem_id, purge_history=purge_history)
    except NeedCodeError as exc:
        _handle_error(exc)

    details: list[str] = []
    if res.stopped_containers:
        details.append(f"stopped container(s): {', '.join(res.stopped_containers)}")
    if res.removed_workspace:
        details.append(f"removed workspace: {res.removed_workspace}")
    if res.removed_draft_record:
        details.append("cleared draft state")
    if purge_history:
        details.append(f"purged {res.removed_submissions} submission(s)")
    console.print(f"[green]Cleaned[/green] `{res.problem_id}` ({'; '.join(details) or 'done'}).")


# ============================================================================
# 4. Practice History & Session Control (`status`, `history`, `resume`, `redo`, `variants`)
# ============================================================================


@app.command("status")
def cmd_status() -> None:
    """Show active problem, container status, drafts, and overall progress."""
    store = PracticeStore()
    cfg = ConfigStore().load()
    runner = PokeyRunner(cfg)
    active = store.get_active_problem()
    drafts = store.list_drafts()
    statuses = store.status_map()

    solved_count = sum(1 for st in statuses.values() if st == PracticeStatus.SOLVED)
    draft_count = sum(1 for st in statuses.values() if st == PracticeStatus.DRAFT)

    console.print(
        Panel(
            f"[bold]Active Problem:[/bold] {active or '<none>'}\n"
            f"[bold]Progress:[/bold] [green]{solved_count} solved[/green], [yellow]{draft_count} in progress[/yellow]",
            title="NeedCode Status",
            border_style="cyan",
        )
    )

    if drafts:
        table = Table(title="Workspaces / Drafts")
        table.add_column("Problem ID", style="cyan")
        table.add_column("Status")
        table.add_column("Attempt", justify="right")
        table.add_column("Elapsed", justify="right")
        table.add_column("Container")
        table.add_column("Workspace", style="dim")
        for d in drafts:
            running = runner.is_running(d.container_name)
            c_state = f"[green]running[/green] ({d.container_name})" if running else f"[dim]stopped[/dim] ({d.container_name})"
            elapsed = store.compute_elapsed_seconds(d)
            table.add_row(
                d.problem_id,
                _status_badge(d.status),
                str(d.attempt_number),
                _format_duration(elapsed),
                c_state,
                str(d.workspace_dir),
            )
        console.print(table)


@app.command("resume")
def cmd_resume(
    problem_id: Optional[str] = typer.Argument(None, help="Problem ID to resume (defaults to active problem)."),
) -> None:
    """Resume a saved draft workspace and ensure its pokeymans container is running."""
    try:
        with console.status("Resuming draft workspace and pokeymans environment..."):
            problem, draft = PracticeService().resume(problem_id)
    except NeedCodeError as exc:
        _handle_error(exc)
    console.print(
        f"[green]Resumed[/green] `{problem.id}` (attempt #{draft.attempt_number}) at `{draft.workspace_dir}` "
        f"(container `{draft.container_name}`)."
    )


@app.command("redo")
def cmd_redo(
    problem_id: Optional[str] = typer.Argument(None, help="Problem ID to reset and redo."),
) -> None:
    """Reset workspace to clean starter code for a fresh attempt (keeps submission history)."""
    try:
        with console.status("Resetting workspace for a fresh attempt..."):
            problem, draft = PracticeService().redo(problem_id)
    except NeedCodeError as exc:
        _handle_error(exc)
    console.print(
        f"[green]Reset[/green] `{problem.id}` for attempt #{draft.attempt_number} at `{draft.workspace_dir}`."
    )


@app.command("variants")
def cmd_variants(
    problem_id: Optional[str] = typer.Argument(None, help="Problem ID (defaults to active problem)."),
) -> None:
    """Show parent, sibling, and child variant problems."""
    try:
        svc = PracticeService()
        pid = svc.resolve_problem_id(problem_id)
        parent, siblings, children = svc.bank.get_variants(pid)
        statuses = svc.store.status_map()
    except NeedCodeError as exc:
        _handle_error(exc)

    rows = []
    if parent:
        rows.append(("parent", parent))
    for s in siblings:
        rows.append(("sibling", s))
    for c in children:
        rows.append(("child", c))

    if not rows:
        console.print(f"[yellow]No linked variants found for `{pid}`.[/yellow]")
        console.print(
            f"Tip: generate a follow-up variant with: "
            f"[bold]needcode author generate \"...\" --parent {pid}[/bold]"
        )
        return

    table = Table(title=f"Variants of `{pid}`")
    table.add_column("Relation", style="magenta")
    table.add_column("ID", style="cyan")
    table.add_column("Title")
    table.add_column("Lang")
    table.add_column("Diff")
    table.add_column("Status")
    for rel, p in rows:
        st = statuses.get(p.id, PracticeStatus.TODO)
        table.add_row(rel, p.id, p.title, p.language, _diff_badge(p.difficulty.value), _status_badge(st))
    console.print(table)


@history_app.command("list")
def history_list(
    problem_id: Optional[str] = typer.Argument(None, help="Filter by problem ID."),
    limit: int = typer.Option(20, "--limit", "-n", help="Max number of submissions to show."),
) -> None:
    """List submission history."""
    records = PracticeStore().list_submissions(problem_id=problem_id, limit=limit)
    if not records:
        console.print("[yellow]No submissions recorded yet.[/yellow]")
        return

    table = Table(title="Submission History")
    table.add_column("#", justify="right", style="bold")
    table.add_column("Problem", style="cyan")
    table.add_column("Attempt", justify="right")
    table.add_column("Result")
    table.add_column("User UT")
    table.add_column("Verify UT")
    table.add_column("Elapsed", justify="right")
    table.add_column("Submitted At", style="dim")

    for r in records:
        table.add_row(
            str(r.id),
            r.problem_id,
            str(r.attempt_number),
            "[green]PASS[/green]" if r.overall_passed else "[red]FAIL[/red]",
            "[green]pass[/green]" if r.user_test_passed else "[red]fail[/red]",
            "[green]pass[/green]" if r.verify_test_passed else "[red]fail[/red]",
            _format_duration(r.elapsed_seconds),
            r.created_at,
        )
    console.print(table)


@history_app.command("show")
def history_show(
    submission_id: int,
    code: bool = typer.Option(False, "--code", "-c", help="Also display saved code & UT snapshot files."),
) -> None:
    """Show details and test outputs for a past submission."""
    rec = PracticeStore().get_submission(submission_id)
    if rec is None:
        err_console.print(f"[red]Submission #{submission_id} not found.[/red]")
        raise typer.Exit(code=1)

    header = (
        f"[bold]Submission:[/bold] #{rec.id}  |  [bold]Problem:[/bold] {rec.problem_id} (attempt #{rec.attempt_number})\n"
        f"[bold]Result:[/bold] {'[green]PASS[/green]' if rec.overall_passed else '[red]FAIL[/red]'}  |  "
        f"[bold]Elapsed:[/bold] {_format_duration(rec.elapsed_seconds)}  |  [bold]At:[/bold] {rec.created_at}\n"
        f"[bold]Snapshot:[/bold] {rec.snapshot_dir}\n"
        f"[bold]Files:[/bold] {', '.join(rec.files) or '-'}"
    )
    if rec.notes:
        header += f"\n[bold]Notes:[/bold] {rec.notes}"
    console.print(Panel(header, title=f"Submission #{rec.id}", border_style="cyan"))
    console.print(Panel(rec.user_test_output or "(no output)", title="User UT Output", border_style="green" if rec.user_test_passed else "red"))
    console.print(Panel(rec.verify_test_output or "(no output)", title="Verification UT Output", border_style="green" if rec.verify_test_passed else "red"))

    if code:
        for rel in rec.files:
            fpath = rec.snapshot_dir / rel
            if fpath.is_file():
                console.print(
                    Panel(
                        Syntax(fpath.read_text(encoding="utf-8", errors="replace"), fpath.suffix.lstrip(".") or "text", line_numbers=True),
                        title=rel,
                    )
                )


@history_app.command("diff")
def history_diff(submission_a: int, submission_b: int) -> None:
    """Show unified diff between two submissions."""
    try:
        diff_text = PracticeStore().diff_submissions(submission_a, submission_b)
    except NeedCodeError as exc:
        _handle_error(exc)

    if not diff_text.strip():
        console.print("[yellow]No file differences between these two submissions.[/yellow]")
        return
    console.print(Syntax(diff_text, "diff", theme="monokai"))


# ============================================================================
# 5. Settings, Doctor, AI & Agent (`config`, `doctor`, `ai`, `agent`)
# ============================================================================


@config_app.command("init")
def config_init(
    force: bool = typer.Option(False, "--force", "-f", help="Overwrite existing config.yaml."),
) -> None:
    """Create default NeedCode configuration file."""
    path = ConfigStore().init(force=force)
    console.print(f"[green]Config ready:[/green] {path}")


@config_app.command("show")
def config_show(
    reveal_key: bool = typer.Option(False, "--reveal-key", help="Show full AI API key instead of masked value."),
) -> None:
    """Show current NeedCode settings."""
    store = ConfigStore()
    cfg = store.load()
    data = cfg.to_dict()
    if not reveal_key:
        data["ai"]["api_key"] = _mask_secret(cfg.ai.api_key)
    rendered = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    console.print(Panel(Syntax(rendered, "yaml"), title=f"Config ({store.path})", border_style="cyan"))


@config_app.command("set")
def config_set(
    key: str = typer.Argument(..., help="Dotted key (e.g. ai.base_url, ai.api_key, docker.force_base_image, agent.coach_mode)."),
    value: str = typer.Argument(..., help="New value."),
) -> None:
    """Update a scalar setting in NeedCode config."""
    try:
        ConfigStore().set_value(key, value)
    except NeedCodeError as exc:
        _handle_error(exc)
    shown = _mask_secret(value) if "api_key" in key else value
    console.print(f"[green]Updated[/green] `{key}` = `{shown}`")


@app.command("doctor")
def cmd_doctor(
    check_gpu: bool = typer.Option(False, "--gpu", help="Also require NVIDIA GPU checks in pokeymans doctor."),
    check_ai: bool = typer.Option(False, "--ai", help="Also test AI API connectivity."),
) -> None:
    """Run host Docker/pokeymans readiness checks, QBank cache checks, and optional AI test."""
    cfg = ConfigStore().load()
    runner = PokeyRunner(cfg)

    table = Table(title="NeedCode & pokeymans Doctor")
    table.add_column("Check", style="cyan")
    table.add_column("Status")
    table.add_column("Detail")

    try:
        for item in runner.doctor(check_gpu=check_gpu):
            st = str(item.status)
            color = {"ok": "green", "warn": "yellow", "fail": "red", "skip": "dim"}.get(st, "white")
            detail = item.detail
            if getattr(item, "remediation", ""):
                detail += f"\n[dim]Fix: {item.remediation}[/dim]"
            table.add_row(item.name, f"[{color}]{st.upper()}[/{color}]", detail)
    except NeedCodeError as exc:
        table.add_row("pokeymans", "[red]FAIL[/red]", str(exc))

    mgr = QBankManager(cfg)
    probs = mgr.list_problems(auto_sync=False)
    table.add_row(
        "qbank-cache",
        "[green]OK[/green]" if probs else "[yellow]WARN[/yellow]",
        f"{len(probs)} problem(s) loaded locally (run `needcode bank sync` to fetch remote QBanks)",
    )

    if check_ai:
        try:
            reply = AIClient(cfg.ai).test_connection()
            table.add_row("ai-api", "[green]OK[/green]", f"{cfg.ai.model} @ {cfg.ai.base_url} -> {reply!r}")
        except NeedCodeError as exc:
            table.add_row("ai-api", "[red]FAIL[/red]", str(exc))
    else:
        ai_status = "[green]CONFIGURED[/green]" if cfg.ai.api_key else "[yellow]UNSET[/yellow]"
        table.add_row("ai-api", ai_status, f"model={cfg.ai.model}, base_url={cfg.ai.base_url}")

    console.print(table)


@ai_app.command("test")
def ai_test() -> None:
    """Send a minimal ping request to test your configured AI API key & base URL."""
    cfg = ConfigStore().load()
    try:
        with console.status(f"Testing AI API ({cfg.ai.model} @ {cfg.ai.base_url})..."):
            reply = AIClient(cfg.ai).test_connection()
    except NeedCodeError as exc:
        _handle_error(exc)
    console.print(f"[green]AI API OK![/green] Response: {reply}")


@agent_app.command("sync")
def agent_sync(
    problem_id: Optional[str] = typer.Argument(None, help="Problem ID (defaults to active problem)."),
    mode: Optional[str] = typer.Option(None, "--mode", "-m", help="Override coach mode: strict | pair | postmortem."),
) -> None:
    """Regenerate AGENT.md (and optional CLAUDE.md) in the problem workspace."""
    coach_mode: CoachMode | None = None
    if mode:
        try:
            coach_mode = CoachMode(mode.strip().lower())
        except ValueError:
            err_console.print("[red]Invalid mode. Choose from: strict, pair, postmortem.[/red]")
            raise typer.Exit(code=1)
    try:
        written = PracticeService().sync_agent(problem_id, mode=coach_mode)
    except NeedCodeError as exc:
        _handle_error(exc)
    for path in written:
        console.print(f"[green]Generated[/green] {path}")



@env_app.command("sync")
def env_sync() -> None:
    """Sync NeedCode's independent `code-env` base-images catalog."""
    cfg = ConfigStore().load()
    try:
        with console.status(f"Syncing code-env ({cfg.docker.base_images_repo}#{cfg.docker.base_images_branch})..."):
            cache_dir = PokeyRunner(cfg).sync_base_images()
    except NeedCodeError as exc:
        _handle_error(exc)
    console.print(f"[green]Synced code-env catalog[/green] to `{cache_dir}`")


@env_app.command("list")
def env_list() -> None:
    """List NeedCode's managed base images from the `code-env` branch."""
    cfg = ConfigStore().load()
    try:
        images = PokeyRunner(cfg).list_base_images()
    except NeedCodeError as exc:
        _handle_error(exc)
    table = Table(title=f"NeedCode Base Images ({cfg.docker.base_images_branch})")
    table.add_column("Name", style="bold cyan", no_wrap=True)
    table.add_column("OS", style="magenta")
    table.add_column("Tags", style="dim")
    table.add_column("Description")
    for img in images:
        table.add_row(img.full_name, img.os, ", ".join(img.tags), img.description)
    console.print(table)

def main() -> None:
    app()


if __name__ == "__main__":
    main()
