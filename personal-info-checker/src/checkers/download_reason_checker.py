"""
This module checks the reasons for downloading personal information.
It analyzes personal data download logs and flags suspicious activities such as:
- Downloads with very short or simple reasons (e.g., "asdfg", "12345").
- Users downloading an excessive total number of records.
- Users downloading data at abnormally high frequency within a short time.
- Downloads outside standard business hours or on holidays/weekends.

`run_check` performs these checks and saves the filtered results to separate
Excel files.
"""

import re
from functools import partial
from typing import Any

import numpy as np
import pandas as pd

from .. import config as cfg
from ..display import print_checker_header, print_info
from ..results import CheckerResult
from ..utils import (
    CheckSpec,
    SourceError,
    filter_by_time_conditions,
    load_source,
    rows_in_bursts,
    run_pipeline,
    source_columns,
)

_JAMO_PATTERN = re.compile(r"[\u3131-\u3163]")
_LATIN_CHARS_PATTERN = re.compile(r"[a-zA-Z]")
_CONSONANT_CLUSTER_PATTERN = re.compile(r"[bcdfghjklmnpqrstvwxyz]{5,}", re.IGNORECASE)
_LATIN_VOWEL_MIN_RATIO = 0.2
_LATIN_MIN_LENGTH = 8


def _unique_char_count_below_5(text: str) -> bool:
    """Check whether the text has 5 or fewer unique characters."""
    return len(set(text)) <= 5


def _has_korean_jamo(text: str) -> bool:
    """Check whether the text contains independent Korean jamo (U+3131–U+3163).

    Normal Korean text uses complete syllable blocks (가-힣). Independent jamo
    indicate keyboard mashing or invalid input.
    """
    return bool(_JAMO_PATTERN.search(text))


def _is_latin_gibberish(text: str) -> bool:
    """Check whether the text is likely Latin keyboard mashing (gibberish).

    Only applies when the text contains at least _LATIN_MIN_LENGTH Latin characters.
    Detects gibberish via vowel ratio below _LATIN_VOWEL_MIN_RATIO or a consonant
    cluster of 5 or more consecutive consonants.
    """
    latin_chars = _LATIN_CHARS_PATTERN.findall(text)
    if len(latin_chars) < _LATIN_MIN_LENGTH:
        return False
    vowel_count = sum(1 for c in latin_chars if c in "aeiouAEIOU")
    vowel_ratio = vowel_count / len(latin_chars)
    if vowel_ratio < _LATIN_VOWEL_MIN_RATIO:
        return True
    return bool(_CONSONANT_CLUSTER_PATTERN.search(text))


def _is_suspicious_reason(reason: Any) -> bool:
    """Check whether a recorded download reason looks invalid.

    A reason is suspicious when it has few unique characters, contains independent
    Korean jamo, or looks like Latin keyboard mashing. A blank cell is not.
    """
    if pd.isna(reason):
        return False
    text = str(reason)
    return (
        _unique_char_count_below_5(text)
        or _has_korean_jamo(text)
        or _is_latin_gibberish(text)
    )


def _load_access_logs(download_dir: str) -> pd.DataFrame | None:
    """Load this month's access logs, or None if they cannot be used."""
    try:
        merged_df = load_source(
            download_dir,
            cfg.PERSONAL_INFO_ACCESS_LOG_PREFIX,
            cfg.PERSONAL_INFO_REPORT_BASE,
        )
    except SourceError as e:
        print_info(e.reason)
        return None

    merged_df = merged_df.drop_duplicates()
    print_info(f"접속기록 로드 완료: {len(merged_df)}건 (중복 제거 후)")
    return merged_df


_REQUIRED_ACCESS_LOG_COLS = frozenset(
    {
        cfg.COL_EMPLOYEE_ID,
        cfg.COL_ACCESS_TIME,
        cfg.COL_PROGRAM_NAME,
    }
)


def _enrich_with_access_log_summary(
    download_df: pd.DataFrame,
    access_log_df: pd.DataFrame,
) -> pd.DataFrame:
    """Summarize the programs each employee used just before every download.

    The first of ``CROSS_REF_WINDOW_STEPS`` that holds an access log decides
    how many minutes to look back.
    """
    result = download_df.copy()
    result[cfg.COL_ACCESS_LOG_SUMMARY] = ""

    if access_log_df.empty:
        return result

    missing = _REQUIRED_ACCESS_LOG_COLS - source_columns(access_log_df)
    if missing:
        print_info(f"접속기록에 필수 컬럼 누락: {missing}. 교차 검증을 건너뜁니다.")
        return result

    # Pre-group: sorted timestamps + labels as numpy arrays per employee
    grouped: dict[str, tuple[Any, Any]] = {}
    for emp_id, group in access_log_df.groupby(cfg.COL_EMPLOYEE_ID):
        sorted_group = group.sort_values(cfg.COL_ACCESS_TIME)
        timestamps = sorted_group[cfg.COL_ACCESS_TIME].values
        labels = sorted_group[cfg.COL_PROGRAM_NAME].astype(str).values
        grouped[str(emp_id)] = (timestamps, labels)

    summaries = result[cfg.COL_ACCESS_LOG_SUMMARY].to_numpy(copy=True)

    emp_ids = result[cfg.COL_EMPLOYEE_ID].values
    access_times = result[cfg.COL_ACCESS_TIME].values

    for i in range(len(result)):
        if pd.isna(emp_ids[i]):
            continue
        emp_id = str(emp_ids[i])
        if emp_id not in grouped:
            continue

        timestamps, labels = grouped[emp_id]
        download_time = access_times[i]

        # Only consider access logs before the download time
        before_mask = timestamps <= download_time
        if not before_mask.any():
            continue

        before_timestamps = timestamps[before_mask]
        before_labels = labels[before_mask]

        # Try expanding windows: 5 -> 10 -> 15
        matched_window = None
        for step in cfg.CROSS_REF_WINDOW_STEPS:
            window_ns = np.timedelta64(step, "m")
            lo = np.searchsorted(
                before_timestamps, download_time - window_ns, side="left"
            )
            hi = len(before_timestamps)
            if lo < hi:
                matched_window = step
                matched_labels = before_labels[lo:hi]
                break

        if matched_window is None:
            continue

        # Build summary: program name with count
        counts: dict[str, int] = {}
        for label in matched_labels:
            label_str = str(label)
            counts[label_str] = counts.get(label_str, 0) + 1

        parts = []
        for label_str, count in counts.items():
            part = label_str
            if count > 1:
                part += f" x{count}"
            parts.append(part)

        summaries[i] = f"[{matched_window}분이내] " + "; ".join(parts)

    result[cfg.COL_ACCESS_LOG_SUMMARY] = summaries
    return result


def run_check(download_dir: str, save_dir: str, prev_month: str) -> CheckerResult:
    """
    Main function to check for suspicious patterns in personal information
    download reasons.

    Reads the download reason log file and applies multiple filters:
    1. Invalid or short download reasons.
    2. High total download count per user.
    3. High download frequency per user within one hour.
    4. Downloads outside business hours or on holidays/weekends.

    Each filtered result set is saved to a separate Excel file.

    Parameters:
        download_dir (str): The directory containing the original download
        reason Excel files.
        save_dir (str): The directory where the generated report Excel files
        will be saved.
        prev_month (str): The previous month in 'YYYYMM' format, used for
        output file naming.

    Returns:
        CheckerResult: Row count of the original data and the outcome of each
        check.

    Raises:
        SourceError: If the input cannot be loaded or the merged workbook saved.
    """
    print_checker_header(cfg.DOWNLOAD_REASON_REPORT_BASE)

    df = load_source(
        download_dir,
        cfg.PERSONAL_INFO_DOWNLOAD_REASON_PREFIX,
        cfg.DOWNLOAD_REASON_REPORT_BASE,
    )

    access_log_df = _load_access_logs(download_dir)
    if access_log_df is not None:
        try:
            df = _enrich_with_access_log_summary(df, access_log_df)
        except Exception as e:
            print_info(
                f"접속기록 교차 검증 중 오류 발생: {e}. 교차 검증 없이 진행합니다."
            )
    else:
        print_info("접속기록 교차 검증을 건너뜁니다.")

    checks = [
        CheckSpec(
            filter_fn=_check_download_sayu,
            suffix=cfg.DOWNLOAD_REASON_INVALID_REASON_SUFFIX,
            description="다운로드 사유 비정상",
        ),
        CheckSpec(
            filter_fn=_filter_high_download_users,
            suffix=cfg.DOWNLOAD_REASON_HIGH_DOWNLOAD_COUNT_SUFFIX,
            description=f"다운로드 {cfg.DOWNLOAD_COUNT_THRESHOLD}건 이상",
        ),
        CheckSpec(
            filter_fn=_filter_high_freq_download,
            suffix=cfg.DOWNLOAD_REASON_HIGH_FREQUENCY_SUFFIX,
            description=f"1시간 내 {cfg.DOWNLOAD_FREQUENCY_THRESHOLD}건 이상 다운로드",
        ),
        CheckSpec(
            filter_fn=partial(
                filter_by_time_conditions,
                off_hours=(cfg.DOWNLOAD_OFF_HOURS_START, cfg.DOWNLOAD_OFF_HOURS_END),
                days_off=True,
            ),
            suffix=cfg.DOWNLOAD_REASON_OFF_HOURS_SUFFIX,
            description="업무 시간 외/휴일 다운로드",
        ),
    ]

    return run_pipeline(
        df, checks, cfg.DOWNLOAD_REASON_REPORT_BASE, save_dir, prev_month
    )


def _check_download_sayu(df: pd.DataFrame) -> pd.DataFrame:
    """
    Filters records with suspicious download reasons, see `_is_suspicious_reason`.

    Parameters:
        df (pd.DataFrame): DataFrame containing download records. Expected columns:
                           `COL_DOWNLOAD_REASON` (download reason),
                           `COL_EMPLOYEE_ID` (employee ID),
                           `COL_ACCESS_TIME` (access timestamp).

    Returns:
        pd.DataFrame: Filtered DataFrame containing records with suspicious
        download reasons,
                      sorted by employee ID and access time.

    Raises:
        ValueError: If the expected download reason column
        (`COL_DOWNLOAD_REASON`) is not found in the DataFrame.
    """
    if cfg.COL_DOWNLOAD_REASON not in source_columns(df):
        raise ValueError(f"'{cfg.COL_DOWNLOAD_REASON}' 컬럼을 찾을 수 없습니다.")

    # On an empty column apply() returns no booleans, and df[...] would pick columns.
    suspicious = df[cfg.COL_DOWNLOAD_REASON].apply(_is_suspicious_reason).astype(bool)
    return df[suspicious].sort_values([cfg.COL_EMPLOYEE_ID, cfg.COL_ACCESS_TIME])


def _filter_high_download_users(df: pd.DataFrame) -> pd.DataFrame:
    """
    Filters users whose total download record count meets or exceeds the threshold.

    Parameters:
        df (pd.DataFrame): DataFrame containing download records. Expected columns:
                           `COL_DOWNLOAD_COUNT` (number of downloaded records),
                           `COL_EMPLOYEE_ID` (employee ID),
                           `COL_ACCESS_TIME` (access timestamp).

    Returns:
        pd.DataFrame: DataFrame containing all download records of users
        meeting or exceeding the threshold, sorted by employee ID and access time.

    Raises:
        ValueError: If the `COL_DOWNLOAD_COUNT` column is missing.
    """
    if cfg.COL_DOWNLOAD_COUNT not in source_columns(df):
        raise ValueError(f"'{cfg.COL_DOWNLOAD_COUNT}' 컬럼을 찾을 수 없습니다.")

    counts = df[cfg.COL_DOWNLOAD_COUNT]
    if not pd.api.types.is_numeric_dtype(counts):
        text = counts.astype("str").str.strip()
        grouped = text.str.fullmatch(r"[0-9]{1,3}(?:,[0-9]{3})+")
        text = text.where(~grouped, text.str.replace(",", "", regex=False))
        try:
            counts = pd.to_numeric(text)
        except ValueError as e:
            raise ValueError(
                f"'{cfg.COL_DOWNLOAD_COUNT}' 값을 숫자로 읽지 못했습니다."
            ) from e
    download_sum_per_user = counts.groupby(df[cfg.COL_EMPLOYEE_ID]).sum()
    target_users = download_sum_per_user[
        download_sum_per_user >= cfg.DOWNLOAD_COUNT_THRESHOLD
    ].index

    return df[df[cfg.COL_EMPLOYEE_ID].isin(target_users)].sort_values(
        [cfg.COL_EMPLOYEE_ID, cfg.COL_ACCESS_TIME]
    )


def _filter_high_freq_download(df: pd.DataFrame) -> pd.DataFrame:
    """
    Filters users who downloaded data at high frequency (threshold or more
    times within one hour).

    Parameters:
        df (pd.DataFrame): DataFrame containing download records. Expected columns:
                           `COL_ACCESS_TIME` (access timestamp),
                           `COL_EMPLOYEE_ID` (employee ID).

    Returns:
        pd.DataFrame: DataFrame containing records corresponding to
        high-frequency download bursts,
                      sorted by employee ID and access time.
                      Returns an empty DataFrame if no such bursts exist.
    """
    return rows_in_bursts(df, np.timedelta64(1, "h"), cfg.DOWNLOAD_FREQUENCY_THRESHOLD)
