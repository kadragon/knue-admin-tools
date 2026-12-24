# Runbook

## Setup

Run the project commands from `personal-info-checker/`.

```bash
uv sync --locked --extra dev       # install all dependencies including dev tools
cp .env.example .env      # copy env template
# Edit .env: set DOWNLOAD_DIR and SAVE_DIR to absolute paths
```

## Run

```bash
uv run korus-checker      # uses DOWNLOAD_DIR and SAVE_DIR from .env
```

The tool runs all checkers. Each one reads this month's downloads with its own prefix from `DOWNLOAD_DIR` (see the data contract in [architecture.md](architecture.md)), and the reports go to `SAVE_DIR/{YYYYMM}/` for the previous month.

## Quality Gates

Run in this order before every commit:

```bash
uv run ruff check src tests scripts                 # lint
uv run ruff format --check src tests scripts        # format check
uv run mypy src                                     # type check
uv run bandit -r src                                # security scan
uv run pytest --cov=src --cov-report=term           # tests (≥80% line, ≥70% branch)
```

From the repository root, run or install the KORUS hooks:

```bash
uv run --project personal-info-checker --locked --extra dev pre-commit run --all-files
uv run --project personal-info-checker --locked --extra dev pre-commit install
```

The root [CI workflow](../../.github/workflows/ci.yml) checks Ruff lint and
formatting, mypy, Bandit, pytest, and the harness on every push or PR to `main`.

## Sweep

**Trigger policy: manual.** Run between features or after any batch of checker changes.

```bash
bash scripts/sweep.sh         # full sweep (lint + doc drift + golden principles + harness freshness)
bash scripts/sweep.sh --quick # lint only
```

## Harness Scripts

| Script | Purpose |
|--------|---------|
| `scripts/validate-harness.sh` | Full structural validation + maturity level report |
| `scripts/sweep.sh` | Lint, doc drift, golden principle spot-check |
| `scripts/reconcile-harness.py` | Remove tasks.md for done or failed sprints; queued issues remain open until their PR closes them |
| `scripts/check-context-size.sh` | Warn if AGENTS.md > 200 lines |
| `scripts/sync-claude-md.sh` | Repair CLAUDE.md → @AGENTS.md (if manually broken) |
| `scripts/symlink-guard.sh` | Repair .agents/skills symlink (if manually broken) |

## Common Failure Modes

| Error | Code | Resolution |
|-------|------|------------|
| `DOWNLOAD_DIR not set` | CFG-001 | Set `DOWNLOAD_DIR` in `.env` or environment |
| `SAVE_DIR not set` | CFG-002 | Set `SAVE_DIR` in `.env` or environment |
| `Input directory not found` | FS-001 | Verify the path in `DOWNLOAD_DIR` exists |
| `No matching input files` | FS-002 | Check that the filename starts with the prefix of the checker followed by the current `YYYYMM`; prefixes are in `src/config.py` |
| `Missing required column` | DATA-001 | Source file is missing a required Korean column; verify schema |
| `Unparseable date/time` | DATA-002 | `접속일시` column has unexpected format; check source file |

## Dependency Updates

Dependabot opens PRs for dependency updates. Before merging:

1. Confirm CI passes on the PR.
2. Check if the update resolves any open Dependabot security alert.
3. For major version bumps, read the changelog and verify no API breakage in `src/`.

## Development Environment

- Python: 3.12 (see `.python-version`)
- Package manager: `uv` (`uv sync` installs all deps)
