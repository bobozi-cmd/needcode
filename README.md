# NeedCode

Personal local coding practice and problem management CLI powered by [pokeymans](https://github.com/bobozi-cmd/pokeymans) Docker environments.

Built to prevent coding fundamental degradation in the AI-coding era:
- **Dual-track Unit Testing**: write your own unit tests AND validate against isolated hidden verification tests.
- **Scene-agnostic Coding on Linux**: NeedCode prepares your workspace and starts the `pokeymans` Docker container automatically. Code inside Docker, on your host IDE, or paste from anywhere — builds and tests always run reproducibly inside `pokeymans`.
- **Git-backed Problem Bank (`QBank` branch)**: official problems live on the `QBank` branch of this repository, and you can attach any custom `(url, branch)` problem bank.
- **AI Integration**: configure any OpenAI-compatible `base_url` + `api_key` for problem authoring & progressive hints (L1–L4), plus automatic `AGENT.md` / `CLAUDE.md` generation to turn external AI agents into anti-spoiler coaches.

---

## Install

```bash
# Prerequisite: install pokeymans in the same Python environment
python3 -m build --wheel --no-isolation
pip install --force-reinstall dist/needcode-*.whl
needcode --version
```

---

## Quick Start

```bash
# 1. Check Docker / pokeymans readiness
needcode doctor

# 2. Sync official QBank branch (or add your own custom git QBank)
needcode bank sync
needcode bank list

# 3. Start practicing a problem (prepares workspace + AGENT.md + starts pokeymans container)
needcode start two-sum-py
needcode show

# 4. Write code & your own UTs anywhere (host workspace or `needcode shell`)
needcode test        # Run your own UTs in pokeymans container
needcode check-ut    # Cross-check your UTs against hidden reference solution
needcode submit      # Run both your UTs and hidden verification UTs

# 5. Review history, diffs, hints, or stop container
needcode history list
needcode history diff 1 2
needcode hint --level 1
needcode stop
```

---

## CLI Overview

### 1. Problem Bank (`needcode bank`)
```text
needcode bank sync [--source NAME]
needcode bank list [--search Q] [--difficulty easy|medium|hard] [--lang python|cpp] [--tag TAG] [--status todo|draft|solved]
needcode bank show <problem_id>
needcode bank sources
needcode bank add-source <name> <git_url> [--branch QBank]
needcode bank remove-source <name>
```

### 2. Problem Authoring (`needcode author`)
```text
needcode author generate "<description>" [--lang python|cpp] [--difficulty medium] [--time 30] [--parent <id>]
needcode author new <problem_id> [--lang python|cpp]
needcode author list
needcode author show <draft_id>
needcode author refine <draft_id> "<revision instruction>"
needcode author edit <draft_id> [relative_file]
needcode author verify <draft_id>
needcode author publish <draft_id> [--repo <qbank_checkout> --branch QBank --push]
```

### 3. Practice (`start`, `show`, `shell`, `test`, `check-ut`, `submit`, `hint`, `stop`)
```text
needcode start <problem_id> [--fresh] [--recreate]
needcode show [problem_id]
needcode shell [problem_id]
needcode test [problem_id]
needcode check-ut [problem_id]
needcode submit [problem_id] [--notes "..."]
needcode hint [problem_id] [--level 1|2|3|4] [--question "..."] [--ai]
needcode stop [problem_id | --all]
```

### 4. Practice History & Session Control
```text
needcode status
needcode resume [problem_id]
needcode redo [problem_id]
needcode variants [problem_id]
needcode history list [problem_id]
needcode history show <submission_id> [--code]
needcode history diff <sub_id_1> <sub_id_2>
```

### 5. Settings, Docker, AI & External Agent (`config`, `doctor`, `ai`, `agent`)
```text
needcode config init
needcode config show [--reveal-key]
needcode config set ai.base_url https://api.openai.com/v1
needcode config set ai.api_key sk-...
needcode config set ai.model gpt-4o-mini
needcode env sync
needcode env list
needcode config set docker.base_images_repo https://github.com/bobozi-cmd/needcode.git
needcode config set docker.base_images_branch code-env
needcode config set docker.default_base_image python
needcode config set docker.default_cpp_base_image cpp
needcode config set docker.default_cuda_base_image cuda
needcode config set agent.coach_mode strict   # strict | pair | postmortem
needcode doctor [--gpu] [--ai]
needcode ai test
needcode agent sync [problem_id] [--mode strict|pair|postmortem]
```
