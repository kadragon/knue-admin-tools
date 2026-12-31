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

Missing directory settings and ZIP or HWPX failures return `1`. Skipped checks
alone return `0` (see [conventions.md](conventions.md#exit-status)). Look for these messages in
the console output. The summary lists skipped checks and failed output formats separately.

| Message | Resolution |
|---------|------------|
| `DOWNLOAD_DIR 환경 변수가 설정되지 않았습니다.` | Set `DOWNLOAD_DIR` in `.env` or environment |
| `SAVE_DIR 환경 변수가 설정되지 않았습니다.` | Set `SAVE_DIR` in `.env` or environment |
| `다운로드 디렉토리를 찾을 수 없습니다` | Verify the path in `DOWNLOAD_DIR` exists |
| `로 시작하는 파일을 찾을 수 없습니다.` | Check that the filename starts with the prefix of the checker followed by the current `YYYYMM`; prefixes are in `src/config.py` |
| `입력 파일을 읽지 못했습니다` | Open the downloaded file in Excel; download it again if it is damaged |
| `ID 컬럼(…)이 없는 입력 파일이 있습니다.` | A source file lacks the ID column named in the message; check its header row |
| `'접속일시' 값을 날짜로 읽지 못했습니다.` | The access time column has an unexpected format; check the source file |
| `병합 파일을 저장하지 못했습니다` | Check the free space and write permission of `SAVE_DIR` and the reason in the message |
| `검사 중 오류 발생` | One check failed, for example on a missing column; the message names the check and the reason |
| `파일 생성 실패` | Check the earlier ZIP or HWPX error and verify the files in the output folder before using them. |
| `파일은 점검 대장 서식과 다릅니다` | No ledger was written. Keep only the original HWPX template in `DOWNLOAD_DIR`, not a finished ledger or an edited copy; the message names the file and what differs |

## Dependency Updates

Dependabot opens PRs for dependency updates. Before merging:

1. Confirm CI passes on the PR.
2. Check if the update resolves any open Dependabot security alert.
3. For major version bumps, read the changelog and verify no API breakage in `src/`.

## Development Environment

- Python: 3.12 (see `.python-version`)
- Package manager: `uv` (`uv sync` installs all deps)
