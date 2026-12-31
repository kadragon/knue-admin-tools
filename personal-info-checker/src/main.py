"""
Main script to execute the data inspection process.

This script dynamically discovers and runs all checker modules within the
`checkers` package.
Each checker must be named in the format `*_checker.py` and contain a function
named `run_check`.

`main` reads the directories from the environment or a `.env` file; importing this
module reads neither.
This script is designed to be executed as the application's primary entry point.
"""

import importlib
import os
import pkgutil
from dataclasses import replace
from types import ModuleType

from dotenv import load_dotenv

from . import checkers
from . import config as cfg
from .config import ZIP_FILE_PREFIXES
from .display import (
    print_error,
    print_header,
    print_info,
    print_summary,
    print_zip_header,
)
from .hwpx_writer import generate_hwpx_report
from .results import CheckerResult
from .utils import (
    SourceError,
    clear_source_cache,
    get_prev_month_yyyymm,
    inspection_clock,
    inspection_today,
    make_save_dir,
    release_save_dir,
    zip_files_by_prefix,
)

CHECKER_ORDER = (
    "login_checker",
    "personal_file_checker",
    "download_reason_checker",
    "ncmarm001_checker",
)


def discover_and_run_checkers(
    download_dir: str, reports_save_dir: str, prev_month_str: str
) -> CheckerResult:
    """
    Dynamically discovers and runs all checker modules within the `checkers` package.
    Modules in CHECKER_ORDER run first (in that order);
    remaining modules follow alphabetically.
    """
    discovered = [
        info.name
        for info in pkgutil.iter_modules(checkers.__path__)
        if info.name.endswith("_checker")
    ]
    ordered = [n for n in CHECKER_ORDER if n in discovered]
    ordered += sorted(n for n in discovered if n not in CHECKER_ORDER)

    total = CheckerResult()
    for module_name in ordered:
        try:
            module: ModuleType = importlib.import_module(
                f".{module_name}", package=checkers.__name__
            )
            checker_func_name = "run_check"  # 표준 진입점 함수 이름
            checker_func = getattr(module, checker_func_name, None)

            if callable(checker_func):
                result = checker_func(download_dir, reports_save_dir, prev_month_str)
                if module_name == "ncmarm001_checker":
                    # Both summaries count only attachments 2–4.
                    result = replace(result, record_count=0)
                total.add(result)
            else:
                reason = (
                    f"'{checker_func_name}' 함수를 찾을 수 없거나 실행할 수 없습니다."
                )
                print_error(f"'{module_name}' 모듈에서 {reason}")
                total.add(CheckerResult.skipped(module_name, reason))

        except SourceError as e:
            print_info(f"{e.reason} 이 검사는 건너뜁니다.")
            total.add(CheckerResult.skipped(e.report_base, e.reason))
        except Exception as e:
            print_error(f"'{module_name}' 검사 중 예상치 못한 오류 발생: {e}")
            total.add(CheckerResult.skipped(module_name, str(e)))

    return total


def _find_hwpx_template(download_dir: str) -> str | None:
    """Find a HWPX template file in download_dir matching the report base prefix."""
    if not os.path.isdir(download_dir):
        return None
    for f in os.listdir(download_dir):
        if f.startswith(cfg.HWPX_REPORT_BASE) and f.endswith(".hwpx"):
            return os.path.join(download_dir, f)
    return None


def _run_inspection(
    download_dir: str, reports_save_dir: str, prev_month_str: str
) -> int:
    """
    Runs the inspection workflow: prints info, discovers/runs checkers,
    zips results, and prints summary.
    """
    clear_source_cache()
    print_header(f"개인정보 처리 현황 자동 점검 ({prev_month_str}월분)")
    print_info(f"원본 데이터 경로: {download_dir}")
    print_info(f"결과 저장 경로: {reports_save_dir}")

    result = discover_and_run_checkers(download_dir, reports_save_dir, prev_month_str)

    failed_outputs = []
    print_zip_header()
    try:
        zip_files_by_prefix(reports_save_dir, ZIP_FILE_PREFIXES)
    except Exception as e:
        failed_outputs.append("ZIP")
        print_error(f"압축 작업 중 오류 발생: {e}")

    # Generate HWPX report if template exists
    try:
        template_path = _find_hwpx_template(download_dir)
        if template_path is not None:
            output_path = os.path.join(
                reports_save_dir,
                f"{cfg.HWPX_REPORT_BASE}_{prev_month_str}.hwpx",
            )
            generate_hwpx_report(
                template_path=template_path,
                output_path=output_path,
                inspection_date=inspection_today(),
                log_count=result.record_count,
                prev_month=prev_month_str,
                outcomes=result.outcomes,
            )
            print_info(f"HWPX 점검 대장 생성: {os.path.basename(output_path)}")
    except Exception as e:
        failed_outputs.append("HWPX")
        print_error(f"HWPX 점검 대장 생성 중 오류 발생: {e}")

    print_summary(reports_save_dir, result.record_count, result.not_run, failed_outputs)
    return 1 if failed_outputs else 0


@inspection_clock()
def main() -> int:
    """
    Main function to execute the data inspection process.

    Determines the target month for analysis (previous month), creates the
    necessary save directory structure,
    and dynamically discovers and runs all checkers within the `checkers` package.
    """
    # .env 파일이 있는 경우 환경 변수를 로드합니다. 이미 설정된 변수가 우선합니다.
    load_dotenv()
    download_dir = os.getenv("DOWNLOAD_DIR")  # 원본 Excel 파일이 있는 디렉토리입니다.
    base_save_dir = os.getenv("SAVE_DIR")  # 출력 보고서가 저장될 기본 디렉토리입니다.

    if not base_save_dir:
        print_error(
            "SAVE_DIR 환경 변수가 설정되지 않았습니다. "
            ".env 파일이나 환경에서 설정해주세요."
        )
        return 1
    if not download_dir:
        print_error(
            "DOWNLOAD_DIR 환경 변수가 설정되지 않았습니다. "
            ".env 파일이나 환경에서 설정해주세요."
        )
        return 1

    prev_month_str = get_prev_month_yyyymm()
    reports_save_dir = make_save_dir(base_save_dir, prev_month_str)
    try:
        return _run_inspection(download_dir, reports_save_dir, prev_month_str)
    finally:
        if reports_save_dir == os.path.join(base_save_dir, prev_month_str):
            release_save_dir(reports_save_dir)


if __name__ == "__main__":
    raise SystemExit(main())
