# Architecture

## Pipeline

```
INPUT (xls*/xlsx files in DOWNLOAD_DIR)
  -> EXTRACT  (read_excel via xlrd/openpyxl, schema validation)
  -> TRANSFORM (normalize columns, compute derived fields)
  -> DETECT   (checker-specific business rules)
  -> OUTPUT   (write xlsx to SAVE_DIR, Rich console summary)
```

## Module Map

| Module | Role |
|--------|------|
| `src/main.py` | Orchestrator — discovers checkers, runs each, aggregates counts, prints summary |
| `src/config.py` | Constants — column names, thresholds, output naming templates |
| `src/utils.py` | File/date utilities — load_source(), run_pipeline() — and the shared filters rows_in_bursts(), filter_by_time_conditions() |
| `src/results.py` | `CheckerResult` — outcomes of completed checks and reasons for checks not run |
| `src/hwpx_writer.py` | Fills the HWPX ledger template from checker outcomes |
| `src/display.py` | Rich console output — tables, progress, summary panel |
| `src/checkers/download_reason_checker.py` | Flags suspicious download reasons (ignoring blank cells), high download totals, frequent downloads and downloads outside working hours or on weekends and public holidays |
| `src/checkers/login_checker.py` | Detects suspicious IP switches and after-hours logins |
| `src/checkers/personal_file_checker.py` | Detects access to other employees' personnel master records and bulk views or saves |
| `src/checkers/ncmarm001_checker.py` | Detects permission grants by registrants outside the allowlist |

## Checker Interface Contract

Every file in `src/checkers/` must expose:

```python
def run_check(download_dir: str, save_dir: str, prev_month: str) -> CheckerResult:
    """Run this checker and write one workbook per finding.

    Args:
        prev_month: Inspected month as YYYYMM, used in the output filenames.

    Returns:
        Record count, the outcome of each completed check, and the checks
        that could not run with their reasons.
    """
```

The orchestrator (`src/main.py`) discovers checkers by importing `src/checkers/` and calling `run_check` on each. It merges the returned `CheckerResult` values and passes them to the HWPX ledger and the console summary; neither reads the finding workbooks back. `load_source()` owns the month, file search, merge and per-run cache of every input, and raises `SourceError` with the reason when an input is missing or unreadable. `run_pipeline()` owns every workbook of a checker: it writes the merged source, then runs each `CheckSpec` and saves, names, prints and records what it found. A check returns one frame, or one named sheet per employee. A check that raised, or whose source raised, is absent from `outcomes`, so its ledger boxes stay blank instead of 정상 or 무.

## Data Contract

- **Input files:** `{prefix}{YYYYMM}*.xls` or `.xlsx`, where `YYYYMM` is the current month, the month of the download. Prefixes and column names are constants in `src/config.py`.

  | Checker | Prefix | Columns used |
  |---------|--------|--------------|
  | `login_checker` | `사용자접속내역_Login내역_` | `교직원ID`, `접속일시`, `IP` |
  | `personal_file_checker` | `개인정보 접속기록 조회_` | `교직원ID`, `접속일시`, `성명`, `프로그램명`, `상세내용`, `수행업무` |
  | `download_reason_checker` | `개인정보 다운로드 사유 조회_` | `교직원ID`, `접속일시`, `다운로드사유`, `다운로드데이터수(건)` |
  | `ncmarm001_checker` | `NCMARM001_` | `등록자신분번호` |

  `load_source()` renames the header variants in `COLUMN_ALIASES` to `교직원ID` and `접속일시`. `download_reason_checker` also reads the `개인정보 접속기록 조회_` files, when present, to summarize recent access.
- **Output file naming:** `YYYYMM` is the previous month. The merged source is `{report base}_{YYYYMM}.xlsx`. `config.finding_filename` names findings `{report base}({suffix})_{YYYYMM}.xlsx`, or `{report base}_{YYYYMM}({suffix}).xlsx` for attachment 3.
- **Output format:** `.xlsx`, written by `save_excel_with_autofit()` in `src/utils.py`
- **Env vars:** `DOWNLOAD_DIR` (input), `SAVE_DIR` (output) — `main()` stops when either is unset

## Dependency Directions

```
main.py  ->  checkers/*  ->  config.py
         ->  utils.py
         ->  display.py
```

No circular imports. `config.py` imports nothing from this project.
`utils.py` and `display.py` are utilities — they do not import from `checkers/`.
