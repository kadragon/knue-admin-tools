# Conventions

## Naming

- Snake_case for all Python identifiers.
- `_` prefix for module-private helpers (not enforced by tools, but enforced at PR).
- Output column names: Korean (must match source data column names exactly).
- Constants in `src/config.py`: `UPPER_SNAKE_CASE`, prefixed by category (`COL_`, `THRESHOLD_`, `DIR_`, etc.).

## Docstrings

Google-style English for all public functions and classes:

```python
def run_check(download_dir: str, save_dir: str, prev_month: str) -> CheckerResult:
    """Run this checker and write one workbook per finding.

    Args:
        download_dir: Path to directory containing input xls* files.
        save_dir: Path to directory where output xlsx is written.
        prev_month: Inspected month as YYYYMM, used in the output filenames.

    Returns:
        Record count and the outcome of each check.
    """
```

Private helpers need one-line docstrings only if the purpose is non-obvious.

## Error Handling

The program has no error codes. It prints a Korean message through `src/display.py`
and goes on with the rest of the inspection where it can.

### Failure Handling

| Failure | Handled in | Console output | Effect |
|---------|------------|----------------|--------|
| `SAVE_DIR` or `DOWNLOAD_DIR` not set | `main()` | `오류:` with the variable name | Ends before any check |
| Source missing, unreadable or not parsable; merged workbook not saved | `SourceError` in `discover_and_run_checkers()` | `▶` with the reason and `이 검사는 건너뜁니다.` | Skips that checker, listed in the summary |
| One check fails | `CheckerResult.record()` | `오류:` with the check and the reason | Skips that check, listed in the summary |
| Any other exception in a checker | `discover_and_run_checkers()` | `오류:` with the module name and the reason | Skips that checker, listed in the summary |
| ZIP creation, HWPX template lookup or HWPX generation fails | `_run_inspection()` | `오류:` with the step and the reason | Continues and lists the failed formats separately from skipped checks in the summary |

Messages and troubleshooting steps are in [runbook.md](runbook.md).

### Exit Status

- `0`: `main()` returned. This includes a missing environment variable and skipped
  checks, so read the console output and the summary, not the status.
- `1`: an exception that `main()` does not catch, with a traceback. For example,
  the folder under `SAVE_DIR` cannot be created.

### Output Channels

- `print_error()`: a failure from the table above.
- `print_info()`: progress, skipped checkers, and warnings (`경고:`) about input rows.
- `logger.warning()`: a value that a check ignores, masked with `***`.

## PIPA / Security Conventions

- **Never log PII.** The columns `교직원ID`, `IP`, `다운로드사유` are personal information. Do not include raw values in log messages. Mask with `***` if a value must appear.
- **Directory paths.** `DOWNLOAD_DIR` and `SAVE_DIR` come from the operator's environment or `.env` and are used as given; a variable already set in the environment wins over `.env`. `main()` checks only that both are set; use absolute paths, because a relative one resolves against the working directory.
- **No unsafe deserialization.** Never load user-supplied data with Python's native binary object serialization formats. Use pandas / openpyxl for Excel files only.
- **No weak hashes.** Do not use MD5 or SHA-1 for any integrity or comparison purpose; prefer SHA-256 if hashing is needed.
- **Dependency security.** Run `uv run bandit -r src` before every commit. Dependabot handles version updates; do not downgrade packages to resolve alerts without checking impact.

## What Tooling Already Enforces

Do not re-document these — the linters are the source of truth:

- Import order, unused imports, whitespace: `ruff`
- Type correctness: `mypy` (strict on public APIs)
- Security patterns: `bandit`
- Markdown lint: `markdownlint`
