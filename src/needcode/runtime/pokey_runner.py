"""pokeymans integration for provisioning problem containers and running isolated tests."""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

import yaml

from needcode.exceptions import RuntimeExecutionError
from needcode.models.config import AppConfig, DEFAULT_CODE_ENV_BRANCH, DEFAULT_CODE_ENV_REPO
from needcode.paths import get_paths
from needcode.models.practice import TestRunResult
from needcode.models.problem import ProblemSpec


def pod_name_for_problem(problem_id: str) -> str:
    """Create a deterministic, Docker-safe pokey pod name for a problem."""
    cleaned = re.sub(r"[^a-z0-9-]+", "-", problem_id.lower()).strip("-")
    if not cleaned:
        cleaned = "problem"
    if len(cleaned) > 32:
        digest = hashlib.sha256(problem_id.encode("utf-8")).hexdigest()[:6]
        cleaned = f"{cleaned[:25]}-{digest}"
    return f"nc-{cleaned}"


def _copy_dir_contents(src_dir: Path, dst_dir: Path) -> None:
    if not src_dir.is_dir():
        return
    for item in src_dir.rglob("*"):
        if item.is_dir():
            continue
        rel = item.relative_to(src_dir)
        target = dst_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)


def _copy_selected_files(src_root: Path, rel_paths: list[str], dst_dir: Path) -> None:
    for rel in rel_paths:
        src = src_root / rel
        if src.is_file():
            dst = dst_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        elif src.is_dir():
            _copy_dir_contents(src, dst_dir / rel)


class PokeyRunner:
    """Bridges NeedCode problem execution with `pokeymans.PokeyClient`."""

    def __init__(self, config: AppConfig, docker_binary: str = "docker") -> None:
        self.config = config
        self.docker_binary = docker_binary
        self._client: Any | None = None

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from pokeymans.base_images.registry import BaseImageRegistry
            from pokeymans.client import PokeyClient
            from pokeymans.runtime.docker import DockerBackend
        except ImportError as exc:
            raise RuntimeExecutionError(
                "`pokeymans` is not installed in the current Python environment. "
                "Install pokeymans first so NeedCode can manage Docker environments."
            ) from exc

        docker = DockerBackend(binary=self.docker_binary)
        repo_url = self.config.docker.base_images_repo or DEFAULT_CODE_ENV_REPO
        branch = self.config.docker.base_images_branch or DEFAULT_CODE_ENV_BRANCH
        digest = hashlib.sha256(f"{repo_url}#{branch}".encode("utf-8")).hexdigest()[:12]
        cache_dir = get_paths().cache_dir / "code-env" / f"{branch}-{digest}"
        registry = BaseImageRegistry(
            repo_url=repo_url,
            branch=branch,
            cache_dir=cache_dir,
            docker=docker,
        )
        self._client = PokeyClient(docker=docker, registry=registry)
        return self._client

    def resolve_base_image(self, problem: ProblemSpec) -> str:
        if self.config.docker.force_base_image:
            return self.config.docker.force_base_image
        if problem.env.base_image:
            return problem.env.base_image
        return self.config.docker.default_base_image_for(problem.language)

    def write_pokey_yaml(
        self,
        problem: ProblemSpec,
        workspace_dir: Path,
        *,
        pod_name: str | None = None,
    ) -> Path:
        """Generate `<workspace_dir>/pokey.yaml` tailored for this problem."""
        workspace_dir.mkdir(parents=True, exist_ok=True)
        resolved_pod = pod_name or pod_name_for_problem(problem.id)
        base_spec = self.resolve_base_image(problem)

        base_block: dict[str, Any] = {
            "repo_url": self.config.docker.base_images_repo or DEFAULT_CODE_ENV_REPO,
            "branch": self.config.docker.base_images_branch or DEFAULT_CODE_ENV_BRANCH,
        }

        # Allow raw Docker image refs (e.g., `ubuntu:24.04` or `pokeymans-base/...:latest`)
        if "/" in base_spec or base_spec.startswith("ubuntu:"):
            base_block["raw_image"] = base_spec
        elif ":" in base_spec:
            name, _, tag = base_spec.partition(":")
            base_block["name"] = name
            base_block["tag"] = tag or "latest"
        else:
            base_block["name"] = base_spec
            base_block["tag"] = "latest"

        run_env = {"PYTHONDONTWRITEBYTECODE": "1", **problem.env.env}
        if self.config.docker.apt_mirror:
            run_env.setdefault("POKEY_APT_MIRROR", self.config.docker.apt_mirror)
        if self.config.docker.pip_index_url:
            run_env.setdefault("POKEY_PIP_INDEX_URL", self.config.docker.pip_index_url)

        payload: dict[str, Any] = {
            "version": "1",
            "name": resolved_pod,
            "mode": "run",
            "base": base_block,
            "logging": {
                "enabled": True,
                "host_dir": f"~/.local/state/pokeymans/logs/{resolved_pod}",
                "container_dir": f"/var/log/{resolved_pod}",
            },
            "resources": {
                "gpus": problem.env.gpus,
                "shm_size": None,
                "network_mode": None,
            },
            "perf": {
                "enabled": True,
                "gpu_profiling": "auto",
                "mount_host_perf": False,
                "pid_host": False,
                "profile_subdir": "profiles",
            },
            "run": {
                "strategy": "runtime",
                "apt": list(problem.env.apt),
                "pip": list(problem.env.pip),
                "requirements_file": None,
                "env_file": None,
                "env": run_env,
                "workdir": "/workspace",
                "entrypoint": "",
                "debug": True,
                "ports": [],
                "mounts": [f"{workspace_dir.resolve()}:/workspace"],
            },
            "dev": {
                "workspace_host": ".",
                "workspace_container": "/workspace",
                "persist_home": True,
                "remote_user": None,
                "ports": [],
                "mounts": [],
                "vscode_extensions": (["llvm-vs-code-extensions.vscode-clangd", "ms-vscode.cmake-tools"] if problem.language in {"cpp", "c++", "c"} else ["ms-python.python"]),
            },
        }

        pokey_path = workspace_dir / "pokey.yaml"
        pokey_path.write_text(
            yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        return pokey_path

    def ensure_up(
        self,
        problem: ProblemSpec,
        workspace_dir: Path,
        *,
        pod_name: str | None = None,
        recreate: bool = False,
    ) -> str:
        """Write `pokey.yaml`, start the pokeymans pod, and wait for bootstrap readiness."""
        from pokeymans.exceptions import PokeyError
        from pokeymans.models.config import PodMode

        pokey_path = self.write_pokey_yaml(problem, workspace_dir, pod_name=pod_name)
        client = self._get_client()
        try:
            pokey_cfg = client.load_config(pokey_path)
            if self.config.docker.generate_devcontainer:
                devcontainer_path = workspace_dir / ".devcontainer" / "devcontainer.json"
                if not devcontainer_path.exists():
                    try:
                        client.dev_init(pokey_cfg, project_dir=workspace_dir, force=False)
                    except PokeyError:
                        # Non-fatal if base image metadata isn't synced yet
                        pass
            status = client.up(pokey_cfg, mode=PodMode.RUN, debug=True, recreate=recreate)
        except PokeyError as exc:
            raise RuntimeExecutionError(f"pokeymans failed to start container: {exc}") from exc

        container_name = status.container_name
        self._wait_for_bootstrap_ready(container_name)
        return container_name

    def _wait_for_bootstrap_ready(self, container_name: str) -> None:
        """Wait until pokeymans `bootstrap.sh` finishes apt/pip installs and enters `sleep infinity`."""
        deadline = time.monotonic() + max(10, self.config.docker.bootstrap_timeout_seconds)
        while time.monotonic() < deadline:
            inspect_proc = subprocess.run(
                [self.docker_binary, "inspect", "-f", "{{.State.Running}}", container_name],
                capture_output=True,
                text=True,
                check=False,
            )
            if inspect_proc.returncode != 0 or inspect_proc.stdout.strip() != "true":
                logs = subprocess.run(
                    [self.docker_binary, "logs", "--tail", "40", container_name],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                detail = (logs.stdout + "\n" + logs.stderr).strip()
                raise RuntimeExecutionError(
                    f"Container `{container_name}` exited during pokeymans bootstrap.\n{detail}"
                )

            ps_proc = subprocess.run(
                [self.docker_binary, "exec", "-w", "/", container_name, "ps", "-eo", "args"],
                capture_output=True,
                text=True,
                check=False,
            )
            if ps_proc.returncode == 0 and "sleep infinity" in ps_proc.stdout:
                return
            time.sleep(0.5)

        raise RuntimeExecutionError(
            f"Timed out waiting for pokeymans bootstrap in container `{container_name}`."
        )

    def stop(self, workspace_dir: Path) -> list[str]:
        """Stop and remove pokeymans container(s) configured in `workspace_dir/pokey.yaml`."""
        pokey_path = workspace_dir / "pokey.yaml"
        if not pokey_path.is_file():
            return []
        from pokeymans.exceptions import PokeyError

        client = self._get_client()
        try:
            pokey_cfg = client.load_config(pokey_path)
            return client.down(pokey_cfg, all_modes=True)
        except PokeyError as exc:
            raise RuntimeExecutionError(f"Failed to stop container: {exc}") from exc

    def is_running(self, container_name: str) -> bool:
        if not container_name:
            return False
        proc = subprocess.run(
            [self.docker_binary, "inspect", "-f", "{{.State.Running}}", container_name],
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode == 0 and proc.stdout.strip() == "true"

    def open_shell(self, workspace_dir: Path) -> int:
        """Open an interactive bash shell inside the problem's pokeymans container."""
        pokey_path = workspace_dir / "pokey.yaml"
        if not pokey_path.is_file():
            raise RuntimeExecutionError(f"Missing pokey.yaml in {workspace_dir}")
        from pokeymans.exceptions import PokeyError
        from pokeymans.models.config import PodMode

        client = self._get_client()
        try:
            pokey_cfg = client.load_config(pokey_path)
            return client.exec(pokey_cfg, ["bash"], mode=PodMode.RUN)
        except PokeyError as exc:
            raise RuntimeExecutionError(f"Failed to open shell: {exc}") from exc

    def exec_command(
        self,
        container_name: str,
        command: str,
        *,
        workdir: str = "/workspace",
        kind: str = "exec",
    ) -> TestRunResult:
        """Execute a shell command inside `container_name` and capture result."""
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                [
                    self.docker_binary,
                    "exec",
                    "-e",
                    "PYTHONDONTWRITEBYTECODE=1",
                    "-w",
                    workdir,
                    container_name,
                    "bash",
                    "-lc",
                    command,
                ],
                capture_output=True,
                text=True,
                timeout=self.config.docker.command_timeout_seconds,
                check=False,
            )
            elapsed = time.monotonic() - t0
            return TestRunResult(
                kind=kind,
                passed=(proc.returncode == 0),
                exit_code=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
                duration_seconds=elapsed,
            )
        except subprocess.TimeoutExpired as exc:
            elapsed = time.monotonic() - t0
            stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            timeout_note = f"\n[needcode] Command timed out after {self.config.docker.command_timeout_seconds}s."
            return TestRunResult(
                kind=kind,
                passed=False,
                exit_code=124,
                stdout=stdout,
                stderr=stderr + timeout_note,
                duration_seconds=elapsed,
            )

    def _compose_cmd(self, build_cmd: str, test_cmd: str) -> str:
        parts = [c.strip() for c in (build_cmd, test_cmd) if c and c.strip()]
        if not parts:
            raise RuntimeExecutionError("No test command configured for this problem.")
        return " && ".join(parts)

    def run_user_tests(self, problem: ProblemSpec, container_name: str) -> TestRunResult:
        """Run user-written UTs directly inside `/workspace` in the pokeymans container."""
        cmd = self._compose_cmd(problem.commands.build, problem.commands.user_test)
        return self.exec_command(container_name, cmd, workdir="/workspace", kind="user_test")

    def run_staged_command(
        self,
        container_name: str,
        *,
        host_stage_dir: Path,
        command: str,
        kind: str,
    ) -> TestRunResult:
        """Copy an isolated staging directory into `/tmp/needcode_*`, execute, and clean up."""
        remote_dir = f"/tmp/needcode_{kind}_{uuid.uuid4().hex[:10]}"
        mkdir_proc = subprocess.run(
            [self.docker_binary, "exec", container_name, "mkdir", "-p", remote_dir],
            capture_output=True,
            text=True,
            check=False,
        )
        if mkdir_proc.returncode != 0:
            raise RuntimeExecutionError(
                f"Failed to prepare staging directory in `{container_name}`: {mkdir_proc.stderr.strip()}"
            )

        try:
            cp_proc = subprocess.run(
                [
                    self.docker_binary,
                    "cp",
                    f"{host_stage_dir}/.",
                    f"{container_name}:{remote_dir}",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if cp_proc.returncode != 0:
                raise RuntimeExecutionError(
                    f"Failed to copy staged files to `{container_name}`: {cp_proc.stderr.strip()}"
                )
            return self.exec_command(container_name, command, workdir=remote_dir, kind=kind)
        finally:
            subprocess.run(
                [self.docker_binary, "exec", container_name, "rm", "-rf", remote_dir],
                capture_output=True,
                text=True,
                check=False,
            )

    def _copy_build_files(self, problem: ProblemSpec, stage: Path) -> None:
        """Stage problem build scaffolding (e.g. CMakeLists.txt) from starter/ for isolated runs."""
        if not problem.starter_dir or not problem.starter_dir.is_dir():
            return
        build_files = list(problem.build_files)
        if not build_files and (problem.starter_dir / "CMakeLists.txt").is_file():
            build_files = ["CMakeLists.txt"]
        if build_files:
            _copy_selected_files(problem.starter_dir, build_files, stage)

    def run_verify_tests(
        self,
        problem: ProblemSpec,
        workspace_dir: Path,
        container_name: str,
    ) -> TestRunResult:
        """Run hidden `verify_tests/` against user's solution without leaking tests to `/workspace`."""
        if not problem.verify_tests_dir or not problem.verify_tests_dir.is_dir():
            raise RuntimeExecutionError(f"Problem {problem.id!r} has no verify_tests/ directory.")

        with tempfile.TemporaryDirectory(prefix="needcode_verify_") as tmp:
            stage = Path(tmp)
            self._copy_build_files(problem, stage)
            if problem.solution_files:
                _copy_selected_files(workspace_dir, problem.solution_files, stage)
            else:
                _copy_dir_contents(workspace_dir, stage)
            _copy_dir_contents(problem.verify_tests_dir, stage)
            cmd = self._compose_cmd(problem.commands.build, problem.commands.verify_test)
            return self.run_staged_command(
                container_name,
                host_stage_dir=stage,
                command=cmd,
                kind="verify_test",
            )

    def run_check_user_tests(
        self,
        problem: ProblemSpec,
        workspace_dir: Path,
        container_name: str,
    ) -> TestRunResult:
        """Cross-check user's UTs against hidden `reference/` solution without leaking reference."""
        if not problem.reference_dir or not problem.reference_dir.is_dir():
            raise RuntimeExecutionError(f"Problem {problem.id!r} has no reference/ directory.")

        with tempfile.TemporaryDirectory(prefix="needcode_checkut_") as tmp:
            stage = Path(tmp)
            self._copy_build_files(problem, stage)
            _copy_dir_contents(problem.reference_dir, stage)
            if problem.user_test_files:
                _copy_selected_files(workspace_dir, problem.user_test_files, stage)
            elif problem.user_tests_dir:
                _copy_dir_contents(problem.user_tests_dir, stage)
            cmd = self._compose_cmd(problem.commands.build, problem.commands.user_test)
            return self.run_staged_command(
                container_name,
                host_stage_dir=stage,
                command=cmd,
                kind="check_ut",
            )

    def run_author_pair(
        self,
        problem: ProblemSpec,
        *,
        code_dir: Path,
        tests_dir: Path,
        test_command: str,
        container_name: str,
        kind: str,
    ) -> TestRunResult:
        """Run an arbitrary `(code_dir, tests_dir)` pair in an isolated temp dir inside container."""
        with tempfile.TemporaryDirectory(prefix=f"needcode_{kind}_") as tmp:
            stage = Path(tmp)
            self._copy_build_files(problem, stage)
            _copy_dir_contents(code_dir, stage)
            _copy_dir_contents(tests_dir, stage)
            cmd = self._compose_cmd(problem.commands.build, test_command)
            return self.run_staged_command(
                container_name,
                host_stage_dir=stage,
                command=cmd,
                kind=kind,
            )

    def doctor(self, *, check_gpu: bool = False) -> list[Any]:
        client = self._get_client()
        return client.doctor(check_gpu=check_gpu)

    def list_base_images(self) -> list[Any]:
        client = self._get_client()
        return client.base_list()

    def sync_base_images(self) -> Path:
        client = self._get_client()
        return client.base_sync(force=True)
