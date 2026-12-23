"""
Checks NCMARM001 permission grant logs for unauthorized escalations.

Reads files prefixed NCMARM001_ from download_dir, excludes registrant IDs
listed in NCMARM001_AUTHORIZED_IDS env var (comma-separated), and saves the
remaining rows to save_dir. The output filename suffix is the
NCMARM001_UNAUTHORIZED_GRANT_SUFFIX constant ("승인없는권한상승", no spaces)
which is used verbatim as a filename token.
"""

import os
from datetime import datetime

import pandas as pd

from .. import config as cfg
from ..display import print_checker_header, print_info
from ..results import CheckerResult
from ..utils import CheckSpec, find_and_prepare_excel_file, run_pipeline


def run_check(download_dir: str, save_dir: str, prev_month: str) -> CheckerResult:
    print_checker_header(cfg.NCMARM001_REPORT_BASE)

    file_prefix = f"{cfg.NCMARM001_FILE_PREFIX}{datetime.today().strftime('%Y%m')}"
    df, _ = find_and_prepare_excel_file(
        download_dir,
        file_prefix,
        save_dir,
        cfg.NCMARM001_REPORT_BASE,
        prev_month,
    )
    if df is None:
        return CheckerResult.skipped(
            cfg.NCMARM001_REPORT_BASE, "입력 파일을 찾거나 읽지 못했습니다."
        )

    allowlist = _load_allowlist()
    print_info(f"승인된 ID 수: {len(allowlist)}건")

    checks = [
        CheckSpec(
            filter_fn=lambda d: _filter_unauthorized_grants(d, allowlist),
            suffix=cfg.NCMARM001_UNAUTHORIZED_GRANT_SUFFIX,
            description="승인 없는 권한 상승",
        )
    ]
    return run_pipeline(df, checks, cfg.NCMARM001_REPORT_BASE, save_dir, prev_month)


def _load_allowlist() -> frozenset[str]:
    raw = os.getenv("NCMARM001_AUTHORIZED_IDS", "")
    return frozenset(tok.strip() for tok in raw.split(",") if tok.strip())


def _filter_unauthorized_grants(
    df: pd.DataFrame, allowlist: frozenset[str]
) -> pd.DataFrame:
    if cfg.COL_REGISTRANT_ID not in df.columns:
        raise ValueError(
            f"'{cfg.COL_REGISTRANT_ID}' 컬럼을 찾을 수 없어 필터링을 할 수 없습니다."
        )
    ids = (
        df[cfg.COL_REGISTRANT_ID]
        .astype(str)
        .str.replace(r"\.0$", "", regex=True)
        .str.strip()
    )
    return df[~ids.isin(allowlist)].copy()
