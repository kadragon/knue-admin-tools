"""
This module checks personal information access logs.
It processes Excel files containing user personal data access records,
merges them if multiple files are found, and performs the following checks:
- Access to 'HR Master' (HR master) program (excluding self-access).
- User's bulk data queries.
- User's bulk data saves.

Filtered results for each check are saved to separate Excel files, and
bulk access reports may
have sheets created per user exceeding the threshold.
"""

import re
from functools import partial

import pandas as pd

from .. import config as cfg
from ..display import print_checker_header
from ..results import CheckerResult
from ..utils import CheckSpec, load_source, run_pipeline, source_columns

# Capture a longer query key at a field boundary. Punctuation after a
# free-text label (e.g. 조회조건-) can also introduce the actual field.
_SKLSTF_PATTERN = re.compile(
    r"(?:(?:^|[?&;])([A-Za-z0-9_.~-]+[.~-]))?(?<!\w)sklstfNo=([^&]*)"
)


def run_check(download_dir: str, save_dir: str, prev_month: str) -> CheckerResult:
    """
    Main function to check personal information access logs.

    Finds all relevant Excel files in `download_dir`, merges them into a
    single DataFrame,
    and applies the following filters:
    1. Access to 'HR Master' (HR master) program (excluding cases where the
       user accesses their own records).
    2. Users who queried an abnormally large number of records
       (`VIEW_THRESHOLD` exceeded).
    3. Users who saved an abnormally large number of records
       (`SAVE_THRESHOLD` exceeded).

    Results of each check are saved to separate Excel files. Reports for bulk access are
    multi-sheet Excel files containing all records of specific users
    exceeding the threshold.

    Parameters:
        download_dir (str): The directory containing the original personal
        information access log Excel files.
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
    print_checker_header(cfg.PERSONAL_INFO_REPORT_BASE)

    df = load_source(
        download_dir,
        cfg.PERSONAL_INFO_ACCESS_LOG_PREFIX,
        cfg.PERSONAL_INFO_REPORT_BASE,
    )
    checks = [
        # 필터 1: '인사마스터'(HR 마스터) 접근, 본인 접근 제외.
        CheckSpec(
            filter_fn=_filter_by_job_master_exclude_detail_id,
            suffix=cfg.PERSONAL_INFO_ACCESS_MASTER_SUFFIX,
            description="인사마스터 타인 조회",
        ),
        # 필터 2, 3: 대량의 기록을 조회하거나 저장하는 사용자.
        CheckSpec(
            filter_fn=partial(
                _split_bulk_users, job="조회", threshold=cfg.VIEW_THRESHOLD
            ),
            suffix=cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_VIEWS_SUFFIX,
            description=f"조회 {cfg.VIEW_THRESHOLD}건 이상",
        ),
        CheckSpec(
            filter_fn=partial(
                _split_bulk_users, job="저장", threshold=cfg.SAVE_THRESHOLD
            ),
            suffix=cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_SAVES_SUFFIX,
            description=f"저장 {cfg.SAVE_THRESHOLD}건 이상",
        ),
    ]
    return run_pipeline(df, checks, cfg.PERSONAL_INFO_REPORT_BASE, save_dir, prev_month)


def _filter_by_job_master_exclude_detail_id(df: pd.DataFrame) -> pd.DataFrame:
    """
    Filters access records to the 'HR Master' (HR master) program.
    Only flags records where 'sklstfNo=' is present with a non-empty value
    that differs from the user's ID. Records without 'sklstfNo=' (or with an
    empty value) are not filtered.

    Parameters:
    df (pd.DataFrame): DataFrame containing personal information access logs.
                       Expected columns: `COL_PROGRAM_NAME`,
                       `COL_EMPLOYEE_ID`,
                       `COL_ACCESS_TIME`, `COL_DETAIL_CONTENT`.

    Returns:
        pd.DataFrame: DataFrame containing filtered records, sorted by
        employee ID and access time.
                      Returns an empty DataFrame if no such records exist.

    Raises:
        ValueError: If required columns for filtering are missing.
    """
    employee_id_col_to_use = cfg.COL_EMPLOYEE_ID

    required_cols = [
        cfg.COL_PROGRAM_NAME,
        employee_id_col_to_use,
        cfg.COL_ACCESS_TIME,
        cfg.COL_DETAIL_CONTENT,
    ]
    available = source_columns(df)
    for col in required_cols:
        if col not in available:
            raise ValueError(
                f"'{col}' 컬럼을 찾을 수 없어 HR 마스터 필터링을 할 수 없습니다."
            )

    # '인사마스터' 프로그램 접근 기록 중, 본인 조회가 아닌 경우만 필터링합니다.
    # 조건 1: '프로그램명'이 '인사마스터'인 기록만 선택합니다.
    hr_master_df = df[df[cfg.COL_PROGRAM_NAME] == "인사마스터"].copy()

    if hr_master_df.empty:
        return hr_master_df

    # 조건 2: '상세내용'에 sklstfNo=가 존재하고 값이 비어있지 않으며,
    #         그 값이 자신의 '직원ID'와 다른 경우만 남깁니다.
    def _is_other_access(emp_id: object, detail: object) -> bool:
        # findall instead of search to prevent parameter-pollution bypass
        # (e.g. sklstfNo=attacker&sklstfNo=victim would fool a single-match check)
        return any(
            not prefix and value != "" and value != str(emp_id)
            for prefix, value in _SKLSTF_PATTERN.findall(str(detail))
        )

    is_other_access = [
        _is_other_access(emp_id, detail)
        for emp_id, detail in zip(
            hr_master_df[employee_id_col_to_use],
            hr_master_df[cfg.COL_DETAIL_CONTENT],
            strict=True,
        )
    ]
    filtered_df = hr_master_df[is_other_access]

    # 결과를 정렬합니다.
    return filtered_df.sort_values([employee_id_col_to_use, cfg.COL_ACCESS_TIME])


def _split_bulk_users(
    df: pd.DataFrame, job: str, threshold: int
) -> list[tuple[str, pd.DataFrame]]:
    """
    Finds users who performed a specific `job` (e.g., 'query', 'save')
    at least `threshold` times.

    Parameters:
        df (pd.DataFrame): DataFrame containing all personal information access logs.
        job (str): The `COL_JOB_PERFORMANCE` value to count (e.g., 'query', 'save').
        threshold (int): The minimum number of times the `job` must be
        performed to flag the user.

    Returns:
        list: For each flagged user, a sheet name made of the ID and the name, and
        the records of that user matching the job.

    Raises:
        ValueError: If required columns (`COL_EMPLOYEE_ID`, `COL_EMPLOYEE_NAME`,
                       `COL_JOB_PERFORMANCE`) are missing.
    """
    available = source_columns(df)
    for col in (cfg.COL_EMPLOYEE_ID, cfg.COL_EMPLOYEE_NAME, cfg.COL_JOB_PERFORMANCE):
        if col not in available:
            raise ValueError(f"'{col}' 컬럼을 찾을 수 없어 작업을 추출할 수 없습니다.")

    job_df = df[df[cfg.COL_JOB_PERFORMANCE] == job]
    return [
        (f"{employee_id}_{records[cfg.COL_EMPLOYEE_NAME].iloc[0]}", records)
        for employee_id, records in job_df.groupby(cfg.COL_EMPLOYEE_ID)
        if len(records) >= threshold
    ]
