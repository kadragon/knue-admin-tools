# KORUS Personal Info Checker Agent Rules

Python CLI that analyzes KORUS access logs to detect personal data misuse
(suspicious downloads, bulk access, IP anomalies, personnel file access).

## Docs Index (read on demand)

| File | When to read |
|------|--------------|
| `docs/architecture.md` | Before changing pipeline, checkers, or layout |
| `docs/conventions.md` | Before coding, error handling, or security work |
| `docs/workflows.md` | When starting any implementation cycle |
| `docs/delegation.md` | Before delegating or when stuck |
| `docs/eval-criteria.md` | When evaluating completed features |
| `docs/runbook.md` | For build/test/run commands and troubleshooting |

## Golden Principles

Project rules and the checks that support them.

1. **TDD: failing test first** — RED → GREEN → REFACTOR for every change.
   Reviewed at PR.
2. **Quality gates green or no merge** — the
   [CI workflow](../.github/workflows/ci.yml) checks Ruff, mypy, Bandit, pytest
   and the harness. The [pre-commit configuration](../.pre-commit-config.yaml)
   also reports line coverage. Review the line and branch coverage targets in
   `docs/eval-criteria.md` before merging.
3. **Never log PII** — columns 교직원ID, IP, 다운로드사유 are PII.
   Mask or omit in logs. Bandit + PR review.
4. **Checker contract** — every `src/checkers/*.py` exposes
   `run_check(download_dir, save_dir, prev_month) -> CheckerResult`, where
   `prev_month` is a `YYYYMM` string.
   A check that could not run goes in `not_run`, never in `outcomes`.
   Enforced by the discovery test in `tests/test_main.py`.
5. **Report output** — Excel reports are `.xlsx` files written by
   `save_excel_with_autofit` in `src/utils.py`. Covered by tests.

## Delegation

| Trigger (objective) | Delegate to | Gate |
|---------------------|-------------|------|
| Exploring an untouched checker | Explore agent | Mandatory before editing |
| Same failure persists after 2 attempts | `codex:rescue` | Mandatory, blocking |
| Non-trivial plan | `codex:rescue --background --effort low` | Mandatory |

## Token Economy

1. Do not re-read a file already read this session. Check only the diff/region.
2. Do not call tools just to confirm information you already have.
3. Run independent tool calls in parallel (reads, grep + glob, etc.).
4. Delegate analysis producing >20 lines of output. Return the conclusion.
5. Do not restate what the user just said.

## Working with Existing Code

- Input files in `DOWNLOAD_DIR`: one filename prefix per checker (`*_PREFIX` in
  `src/config.py`) followed by the current `YYYYMM`; `.xls` or `.xlsx`.
- Output files in `SAVE_DIR/{YYYYMM}/`, named by `config.finding_filename` with the
  previous `YYYYMM`.
- Required columns differ per checker; see the data contract in
  `docs/architecture.md`.
- New checker: a `src/checkers/*_checker.py` module with `run_check`, found by
  `src/main.py` discovery.
- Run: `uv run korus-checker` (entry point in `pyproject.toml`).
- Env: copy `.env.example` → `.env`, set `DOWNLOAD_DIR` / `SAVE_DIR`.

## Language Policy

- Code, commits, docs: English.
- User-facing console output and Korean column names: Korean (as-is from source data).

## Maintenance

Update this file **only** when ALL of the following are true:

1. Information is not directly discoverable from code / config / manifests / docs
2. It is operationally significant — affects build, test, deploy, or runtime safety
3. It would likely cause mistakes if left undocumented
4. It is stable and not task-specific

**Never add:** architecture summaries, directory overviews, style conventions
already enforced by tooling, anything already visible in the repo, or temporary
or task-specific instructions.

Prefer modifying or removing outdated entries over appending. When unsure, add
a short inline `TODO:` comment.

Size budget: target ≤100 lines, hard warn >200. Move long content to
`docs/*.md` and leave a pointer here.

Use a feature branch and open a PR against the integrated repository's `main`.

**Context anxiety:** Prefer context resets over compaction. At the start of
multi-session work, write `handoff-{feature}.md` (see `docs/workflows.md`).
