"""
This module provides utility functions for common tasks such as date
manipulation, directory creation,
Excel file processing (saving with auto-fit column widths), searching for
and preparing specific Excel files to process.
"""

import os
import re
import tempfile
import unicodedata
import zipfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Literal

import holidays
import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from . import config as cfg
from .display import (
    print_error,
    print_info,
    print_result,
    print_zip_result,
    print_zip_warning,
)
from .results import CheckerResult

# --- KORUS Excel style constants ---
_THIN_SIDE = Side(style="thin", color="E5E5E5")
_HEADER_FILL = PatternFill(start_color="F4F4F4", end_color="F4F4F4", fill_type="solid")
_HEADER_FONT = Font(name="Pretendard", size=12, color="333333")
_DATA_FONT = Font(name="Pretendard", size=11, color="333333")
_CENTER_ALIGN = Alignment(horizontal="center", vertical="center", wrap_text=True)
_LEFT_ALIGN = Alignment(horizontal="left", vertical="center", wrap_text=True)
_HEADER_ROW_HEIGHT = 30
_DATA_ROW_HEIGHT = 27
_LEFT_ALIGN_WIDTH_THRESHOLD = 20
_MAX_COLUMN_WIDTH = 55  # ~400px
# Excel allows an apostrophe inside a sheet name but not at either end.
_FORBIDDEN_SHEET_CHARS = re.compile(r"[\[\]:*?/\\]|^'|'$")


def _display_width(text: str) -> int:
    """Calculate approximate display width accounting for wide (CJK) characters."""
    width = 0
    for ch in text:
        if unicodedata.east_asian_width(ch) in ("W", "F"):
            width += 2
        else:
            width += 1
    return width


def _apply_korus_style(ws: Worksheet) -> None:
    """Apply KORUS-style formatting to a worksheet.

    Applies consistent styling matching the KORUS system export format:
    header band with light grey fill, Pretendard font, subtle borders,
    and auto-fit column widths with CJK-aware width calculation.
    """
    max_col = ws.max_column
    max_row = ws.max_row

    if not max_col or not max_row or max_row < 1:
        return

    thin = _THIN_SIDE

    # First pass: calculate column widths and determine alignment per column
    col_max_data_widths: list[int] = []
    for col_idx in range(1, max_col + 1):
        max_width = 0
        max_data_width = 0
        col_letter = get_column_letter(col_idx)

        for row_idx in range(1, max_row + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            if cell.value is not None:
                w = _display_width(str(cell.value))
                max_width = max(max_width, w)
                if row_idx > 1:
                    max_data_width = max(max_data_width, w)

        adjusted = max_width + 2 if max_width > 0 else 10
        ws.column_dimensions[col_letter].width = min(adjusted, _MAX_COLUMN_WIDTH)
        col_max_data_widths.append(max_data_width)

    col_alignments = [
        _LEFT_ALIGN if w > _LEFT_ALIGN_WIDTH_THRESHOLD else _CENTER_ALIGN
        for w in col_max_data_widths
    ]

    # Apply formatting to all rows in a single pass
    for row_idx in range(1, max_row + 1):
        is_header = row_idx == 1
        ws.row_dimensions[row_idx].height = (
            _HEADER_ROW_HEIGHT if is_header else _DATA_ROW_HEIGHT
        )
        for col_idx in range(1, max_col + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            # Reports contain log text, even when openpyxl inferred a formula or error.
            if cell.data_type in ("f", "e"):
                cell.data_type = "s"
            cell.font = _HEADER_FONT if is_header else _DATA_FONT
            cell.alignment = _CENTER_ALIGN if is_header else col_alignments[col_idx - 1]
            if is_header:
                cell.fill = _HEADER_FILL
            has_left = col_idx == 1
            cell.border = Border(
                top=thin if is_header else None,
                bottom=thin,
                left=thin if has_left else None,
                right=thin,
            )


_INSPECTION_DATE: ContextVar[datetime | None] = ContextVar(
    "inspection_date", default=None
)


@contextmanager
def inspection_clock() -> Iterator[None]:
    """Use one date for input selection, output names and the inspection ledger."""
    token = _INSPECTION_DATE.set(datetime.today())
    try:
        yield
    finally:
        _INSPECTION_DATE.reset(token)


def inspection_today() -> datetime:
    """Return the inspection start date, or today for standalone checker calls."""
    return _INSPECTION_DATE.get() or datetime.today()


def get_prev_month_yyyymm() -> str:
    """
    Calculates the previous month from the current date and returns it as a
    string in 'YYYYMM' format.

    Returns:
        str: The previous month in 'YYYYMM' format.
    """
    today = inspection_today()
    prev_month_date = today - relativedelta(months=1)
    return prev_month_date.strftime("%Y%m")


def make_save_dir(base_save_dir: str, prev_month: str) -> str:
    """Keep the first inspection in YYYYMM and isolate subsequent reports."""
    month_dir = os.path.join(base_save_dir, prev_month)
    if not os.path.exists(month_dir):
        os.makedirs(month_dir, exist_ok=True)
        print(f"폴더 생성: {month_dir}")
    if not any(name.startswith("run-") for name in os.listdir(month_dir)):
        # Reserve the first run before checking for existing reports. A previous
        # owner may have published them just before releasing the reservation.
        marker = Path(month_dir, ".run-001")
        with suppress(FileExistsError):
            marker.touch(exist_ok=False)
            if not any(
                name.lower().endswith((".xlsx", ".zip", ".hwpx"))
                for name in os.listdir(month_dir)
            ):
                return month_dir
            marker.unlink()
    index = 2
    while True:
        run_dir = os.path.join(month_dir, f"run-{index:03d}")
        try:
            os.mkdir(run_dir)
            return run_dir
        except FileExistsError:
            index += 1


def release_save_dir(save_dir: str) -> None:
    """Release the first run's reservation, including after an empty inspection."""
    Path(save_dir, ".run-001").unlink(missing_ok=True)


def _unique_sheet_name(name: str, used: set[str]) -> str:
    """Return a valid sheet name not in ``used`` (case-folded) and add it there."""
    base = _FORBIDDEN_SHEET_CHARS.sub("_", name[: cfg.SHEET_NAME_MAX_CHARS])
    result = base
    number = 2
    while result.casefold() in used:
        suffix = f"_{number}"
        result = base[: cfg.SHEET_NAME_MAX_CHARS - len(suffix)] + suffix
        number += 1
    used.add(result.casefold())
    return result


def _failure_reason(error: Exception) -> str:
    """Describe a file error without its text, which may quote a path or contents."""
    return isinstance(error, OSError) and error.strerror or type(error).__name__


def save_excel_with_autofit(
    data: pd.DataFrame | list[tuple[str, pd.DataFrame]], path: str
) -> None:
    """
    Saves one or more DataFrames to an Excel file with KORUS-style formatting.

    Applies Pretendard font, light grey header band, subtle borders,
    auto-fit column widths, and appropriate row heights. The file appears at
    ``path`` only when every sheet was written.

    Parameters:
        data: The DataFrame to save, or pairs of sheet name and DataFrame. Each pair
        gets its own sheet: characters that Excel forbids become "_", and a name
        already taken gets a number.
        path (str): The full path (including filename) where the Excel file
        will be saved.

    Raises:
        ValueError: If the file cannot be written. The text names the reason without
            any cell value.
    """
    sheets = [("Sheet1", data)] if isinstance(data, pd.DataFrame) else data
    try:
        _write_workbook(sheets, path)
    except Exception as e:
        raise ValueError(f"엑셀 저장 오류({_failure_reason(e)})") from e


def _write_workbook(sheets: list[tuple[str, pd.DataFrame]], path: str) -> None:
    """Write every sheet to a staged file, then move it to ``path``."""
    used: set[str] = set()
    with tempfile.TemporaryDirectory(dir=os.path.dirname(path) or ".") as tmp:
        staged = os.path.join(tmp, "report.xlsx")
        # ExcelWriter.__exit__ saves even when to_excel fails before creating a sheet.
        with open(staged, "wb") as output:
            writer = pd.ExcelWriter(output, engine="openpyxl")
            for name, df in sheets:
                sheet_name = _unique_sheet_name(name, used)
                df.to_excel(writer, sheet_name=sheet_name, index=False)
            for ws in writer.book.worksheets:
                _apply_korus_style(ws)
            writer.close()
        os.replace(staged, path)


class SourceError(Exception):
    """A checker's source could not be loaded or its merged workbook saved."""

    def __init__(self, report_base: str, reason: str) -> None:
        super().__init__(reason)
        self.report_base = report_base
        self.reason = reason


def _find_excel_files(download_dir: str, file_prefix: str) -> list[str]:
    """Finds a list of Excel files in the specified directory based on prefix
    and extension."""
    if not download_dir or not os.path.isdir(download_dir):
        raise OSError(f"다운로드 디렉토리를 찾을 수 없습니다: {download_dir}")

    matched_files = [
        f
        for f in os.listdir(download_dir)
        if f.startswith(file_prefix) and f.lower().endswith(cfg.EXCEL_EXTENSIONS)
    ]
    # Log count only — raw filenames must not be logged (PIPA compliance)
    print_info(f"파일 검색: '{file_prefix}' 접두사 파일 {len(matched_files)}개 발견")
    if not matched_files:
        raise OSError(f"'{file_prefix}'로 시작하는 파일을 찾을 수 없습니다.")
    return matched_files


def _standardize_headers(df: pd.DataFrame, id_column: str) -> pd.DataFrame:
    """Rename the known header variants of one file to the standard columns.

    Raises:
        ValueError: If the file has rows but no ``id_column``.
    """
    for standard, aliases in cfg.COLUMN_ALIASES.items():
        found = [alias for alias in aliases if alias in df.columns]
        if standard in df.columns or not found:
            continue
        if len(found) > 1:
            print_info(
                f"경고: 입력 파일에 '{found[0]}'과 '{found[1]}' 컬럼이 모두 "
                f"존재합니다. '{found[0]}'을 '{standard}'로 우선 사용합니다."
            )
        df = df.rename(columns={found[0]: standard})

    # Merging would leave this file's rows without the ID that the checks use.
    if not df.empty and id_column not in df.columns:
        known = ", ".join((id_column, *cfg.COLUMN_ALIASES.get(id_column, ())))
        raise ValueError(f"ID 컬럼({known})이 없는 입력 파일이 있습니다.")
    return df


def _encode_text(value: object) -> bytes | None:
    # Pandas applies its missing-text list even after a str converter. Bytes
    # protect literal IDs and reasons such as "NA" without changing other columns.
    if pd.isna(value) or value == "":
        return None
    return str(value).encode("utf-8")


def _merge_and_preprocess_files(
    excel_files: list[str], download_dir: str, id_column: str = cfg.COL_EMPLOYEE_ID
) -> pd.DataFrame:
    """Reads the list of Excel files, merges them into a single DataFrame,
    and preprocesses it."""
    # Numeric inference drops leading zeros in IDs and turns compact dates
    # into integers that to_datetime would interpret as Unix nanoseconds.
    time_columns = (cfg.COL_ACCESS_TIME, *cfg.COLUMN_ALIASES[cfg.COL_ACCESS_TIME])
    literal_columns = (
        cfg.COL_DOWNLOAD_REASON,
        cfg.COL_EMPLOYEE_ID,
        *cfg.COLUMN_ALIASES[cfg.COL_EMPLOYEE_ID],
        cfg.COL_REGISTRANT_ID,
    )
    all_dfs = []
    for file_name in excel_files:
        file_path = os.path.join(download_dir, file_name)
        try:
            engine: Literal["calamine", "xlrd"] = (
                "calamine" if file_path.lower().endswith(".xlsx") else "xlrd"
            )
            df = pd.read_excel(
                file_path,
                engine=engine,
                dtype=dict.fromkeys(time_columns, str),
                converters=dict.fromkeys(literal_columns, _encode_text),
            )
            for col in literal_columns:
                if col in df.columns:
                    df[col] = df[col].map(
                        lambda value: (
                            value.decode("utf-8") if isinstance(value, bytes) else value
                        )
                    )
            all_dfs.append(df)
        except Exception as e:
            reason = _failure_reason(e)
            print_error(f"입력 파일 처리 중 오류 발생: {reason}")
            raise ValueError(f"입력 파일을 읽지 못했습니다: {reason}") from e

    frames = [_standardize_headers(df, id_column) for df in all_dfs]
    merged_df = pd.concat(frames, ignore_index=True)
    # concat fills missing columns with nulls. Keep the full workbook, but
    # distinguish absent headers from individual blank cells in each check.
    partial_columns: set[str] = set()
    for frame in frames:
        if not frame.empty:
            partial_columns.update(merged_df.columns.difference(frame.columns))
    merged_df.attrs["partial_columns"] = partial_columns

    # 표준화된 "접속일시" 컬럼이 존재하면 datetime으로 변환
    if cfg.COL_ACCESS_TIME in merged_df.columns:
        try:
            times = (
                merged_df[cfg.COL_ACCESS_TIME]
                .astype("str")
                .str.strip()
                .replace("", None)
            )
            # Parse varying precision per cell only for year-first dates.
            # Otherwise infer one day/month order for the entire column.
            year_first = times.dropna().str.match(r"^\d{4}[-./]?\d").all()
            # A day above 12 disambiguates earlier rows such as 05/12.
            day_first = (
                not year_first
                and times.str.match(
                    r"^(?:1[3-9]|2[0-9]|3[01])[-./]\d{1,2}[-./]\d{4}"
                ).any()
            )
            merged_df[cfg.COL_ACCESS_TIME] = pd.to_datetime(
                times, format="mixed" if year_first else None, dayfirst=bool(day_first)
            )
        except Exception as e:
            raise ValueError(
                f"'{cfg.COL_ACCESS_TIME}' 값을 날짜로 읽지 못했습니다."
            ) from e

    # A blank cell makes pandas read a numeric ID column as float ("1001.0").
    for col in (cfg.COL_EMPLOYEE_ID, cfg.COL_REGISTRANT_ID):
        if col in merged_df.columns:
            merged_df[col] = (
                merged_df[col]
                .astype("str")
                .str.strip()
                .str.replace(r"\.0$", "", regex=True)
                .replace("", None)
            )

    if id_column == cfg.COL_EMPLOYEE_ID and id_column in merged_df.columns:
        blank_ids = int(merged_df[cfg.COL_EMPLOYEE_ID].isna().sum())
        if blank_ids:
            print_info(
                f"경고: '{cfg.COL_EMPLOYEE_ID}'가 빈 행 {blank_ids}건은 "
                "직원별 건수 검사에 포함되지 않습니다."
            )

    return merged_df


_SOURCE_CACHE: dict[tuple[str, str, str], pd.DataFrame] = {}


def load_source(
    download_dir: str,
    file_prefix: str,
    report_base: str,
    id_column: str = cfg.COL_EMPLOYEE_ID,
) -> pd.DataFrame:
    """Load this month's downloads of one log as a single standardized frame.

    KORUS exports carry the month they were downloaded, so the current YYYYMM is
    appended to ``file_prefix``. Each source is read once per inspection; callers
    get their own copy. Employee and registrant IDs are text without a float
    suffix; blank IDs stay missing. Every file with rows must have ``id_column``,
    the ID that the checks of this log use.

    Raises:
        SourceError: If the files are missing, unreadable, or cannot be parsed.
    """
    month_prefix = f"{file_prefix}{inspection_today():%Y%m}"
    key = (download_dir, month_prefix, id_column)
    if key not in _SOURCE_CACHE:
        try:
            excel_files = _find_excel_files(download_dir, month_prefix)
            _SOURCE_CACHE[key] = _merge_and_preprocess_files(
                excel_files, download_dir, id_column
            )
        except Exception as e:
            raise SourceError(report_base, str(e)) from e
    return _SOURCE_CACHE[key].copy()


def clear_source_cache() -> None:
    """Discard cached input frames between inspections."""
    _SOURCE_CACHE.clear()


def _save_merged_excel(
    df: pd.DataFrame, save_dir: str, report_base: str, prev_month: str
) -> None:
    """Write the monthly source workbook.

    Raises:
        SourceError: If the workbook cannot be written.
    """
    print_info(f"{report_base} 원본 데이터: {len(df)}건")
    filename = f"{report_base}_{prev_month}.xlsx"
    try:
        os.makedirs(save_dir, exist_ok=True)
        save_excel_with_autofit(df, os.path.join(save_dir, filename))
    except Exception as e:
        raise SourceError(report_base, f"병합 파일을 저장하지 못했습니다: {e}") from e
    print_info(f"모든 파일을 합쳐 '{filename}'(으)로 저장했습니다.")


def zip_files_by_prefix(target_dir: str, prefix_list: list[str]) -> None:
    """Publish each prefix's ZIP only after all matching workbooks are written."""
    files = [f for f in os.listdir(target_dir) if f.endswith(".xlsx")]

    for prefix in prefix_list:
        matched = [f for f in files if f.startswith(prefix)]
        if not matched:
            print_zip_warning(prefix)
            continue

        zip_name = f"{prefix}.zip"
        with tempfile.TemporaryDirectory(dir=target_dir) as tmp:
            staged = os.path.join(tmp, "archive.zip")
            with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED) as zipf:
                for filename in matched:
                    zipf.write(os.path.join(target_dir, filename), arcname=filename)
            os.replace(staged, os.path.join(target_dir, zip_name))

        print_zip_result(zip_name, len(matched))


def source_columns(df: pd.DataFrame) -> set[str]:
    """Return headers available in every source file with rows."""
    return set(df.columns).difference(df.attrs.get("partial_columns", ()))


def _timed_rows(df: pd.DataFrame) -> pd.DataFrame:
    if cfg.COL_ACCESS_TIME not in source_columns(df):
        raise ValueError(f"'{cfg.COL_ACCESS_TIME}' 컬럼을 찾을 수 없습니다.")
    return df.dropna(subset=[cfg.COL_ACCESS_TIME])


def filter_by_time_conditions(
    df: pd.DataFrame,
    off_hours: tuple[int, int] | None = None,
    days_off: bool = False,
) -> pd.DataFrame:
    """Return the rows accessed outside working time.

    Args:
        df: Rows with an employee ID and an access time.
        off_hours: ``(start, end)`` hours of the night range, crossing midnight:
            ``start`` onwards or before ``end``. None skips the hour condition.
        days_off: Whether weekends and Korean public holidays also match.

    Returns:
        The rows matching either condition, sorted by employee ID and access time.
        Rows without an access time match neither.
    """
    df = _timed_rows(df)
    times = df[cfg.COL_ACCESS_TIME].dt
    mask = pd.Series(False, index=df.index)

    if off_hours is not None:
        start, end = off_hours
        mask |= (times.hour < end) | (times.hour >= start)

    if days_off:
        kr_holidays = holidays.KR(years=times.year.unique())  # type: ignore [attr-defined]
        mask |= times.day_of_week >= 5  # Monday is 0, Sunday is 6
        mask |= times.date.isin(kr_holidays)

    return df[mask].sort_values([cfg.COL_EMPLOYEE_ID, cfg.COL_ACCESS_TIME])


def rows_in_bursts(
    df: pd.DataFrame,
    window: np.timedelta64,
    minimum: int,
    distinct_col: str | None = None,
) -> pd.DataFrame:
    """Return the rows of every time window that is dense for one employee.

    A window opens at each of an employee's rows and includes both ends,
    ``[t, t + window]``. It is dense when it holds at least ``minimum`` rows, or at
    least ``minimum`` distinct non-null ``distinct_col`` values when that column is
    given. Rows without an access time belong to no window.

    Returns:
        The rows of all dense windows, sorted by employee ID and access time.
    """
    # NaT would sort to the array end and form a spurious dense window.
    df = _timed_rows(df)
    flagged: list[np.ndarray] = []

    for _, group in df.groupby(cfg.COL_EMPLOYEE_ID, sort=False):
        times = group[cfg.COL_ACCESS_TIME].to_numpy()
        order = np.argsort(times, kind="mergesort")
        times = times[order]
        lo = np.searchsorted(times, times, side="left")
        hi = np.searchsorted(times, times + window, side="right")
        if distinct_col is None:
            sizes = hi - lo
        else:
            # Nulls get code -1 and do not count as a value.
            codes = pd.factorize(group[distinct_col])[0][order]
            sizes = np.array(
                [
                    np.unique(codes[a:b][codes[a:b] >= 0]).size
                    for a, b in zip(lo, hi, strict=True)
                ]
            )
        dense = sizes >= minimum
        if not dense.any():
            continue

        # Union of the dense [lo, hi) ranges as a difference array.
        diff = np.zeros(times.size + 1, dtype=np.int64)
        np.add.at(diff, lo[dense], 1)
        np.add.at(diff, hi[dense], -1)
        covered = np.cumsum(diff[:-1]) > 0
        flagged.append(group.index.to_numpy()[order][covered])

    if not flagged:
        return pd.DataFrame(columns=df.columns)

    idx = np.sort(np.concatenate(flagged))
    return df.loc[idx].sort_values([cfg.COL_EMPLOYEE_ID, cfg.COL_ACCESS_TIME])


# One frame, or a sheet name and a frame for each employee found.
Findings = pd.DataFrame | list[tuple[str, pd.DataFrame]]


@dataclass
class CheckSpec:
    """One check of a checker: what it finds, and how the finding is named."""

    filter_fn: Callable[[pd.DataFrame], Findings]
    suffix: str
    description: str


def _run_and_save_check(df: pd.DataFrame, spec: CheckSpec, save_path: str) -> bool:
    """Run one check, save and print what it found; True if it detected anything."""
    found = spec.filter_fn(df)
    description = spec.description
    if len(found) == 0:
        print_result(is_detected=False, description=description)
        return False

    save_excel_with_autofit(found, save_path)
    if isinstance(found, list):
        description = f"{description} ({len(found)}명)"
    print_result(
        is_detected=True,
        description=description,
        filename=os.path.basename(save_path),
    )
    return True


def run_pipeline(
    df: pd.DataFrame,
    checks: list[CheckSpec],
    report_base: str,
    save_dir: str,
    prev_month: str,
) -> CheckerResult:
    """Write every workbook of one checker: the merged source, then the findings.

    Each check runs against ``df`` and gets a workbook only when it finds something.
    A check that fails is listed as not run and does not stop the others.

    Raises:
        SourceError: If the merged source cannot be written. No check runs then.
    """
    _save_merged_excel(df, save_dir, report_base, prev_month)

    result = CheckerResult(record_count=len(df))
    for spec in checks:
        filename = cfg.finding_filename(report_base, spec.suffix, prev_month)
        result.record(
            (report_base, spec.suffix),
            spec.description,
            partial(_run_and_save_check, df, spec, os.path.join(save_dir, filename)),
        )
    return result
