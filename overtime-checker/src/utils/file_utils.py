"""
Contains utility functions for file system operations like finding, copying, and converting files.
"""
import os
import shutil
import stat
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from uuid import uuid4

import pandas as pd

from utils.date_utils import get_current_and_previous_month


OVERTIME_APPROVAL_FILE_START = "초과근무승인(서무용)_"
OVERTIME_MONTHLY_AGGREGATE_FILE_START = "초과근무월집계_"
TARGET_OVERTIME_APPROVAL_FILENAME = "초과근무내역("
TARGET_OVERTIME_MONTHLY_AGGREGATE_FILENAME = "초과근무월집계("

# File type -> start of the downloaded name, start of the copy's name
SOURCE_FILES = {
    "초과근무승인": (OVERTIME_APPROVAL_FILE_START, TARGET_OVERTIME_APPROVAL_FILENAME),
    "초과근무월집계": (OVERTIME_MONTHLY_AGGREGATE_FILE_START, TARGET_OVERTIME_MONTHLY_AGGREGATE_FILENAME),
}


@contextmanager
def staged_output(path: str) -> Iterator[str]:
    """Publish a complete file with one same-filesystem rename."""
    destination = Path(path).resolve()
    # Create a sibling so new files inherit the destination folder's defaults.
    temporary = destination.with_name(f".{uuid4().hex}{Path(path).suffix}")
    temporary.touch(exist_ok=False)
    try:
        yield str(temporary)
        if destination.exists():
            if not os.access(destination, os.W_OK):
                raise PermissionError("기존 파일에 쓰기 권한이 없습니다.")
            shutil.copymode(destination, temporary)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def staged_run(work_dir: str, month: str) -> Iterator[tuple[str, str]]:
    """Publish the complete month in one rename, keeping earlier runs intact."""
    month_dir = Path(work_dir) / month
    destination = month_dir
    index = 2
    while os.path.lexists(destination):
        destination = month_dir / f"run-{index:03d}"
        index += 1

    # Create a sibling with the destination parent's default permissions.
    staging = destination.parent / f".overtime-{uuid4().hex}"
    staging.mkdir(parents=True)
    try:
        yield str(staging), str(destination)
        (staging / month).rename(destination)
    except BaseException:
        shutil.rmtree(staging)
        raise
    # The reports are already published. Only the empty wrapper remains.
    with suppress(OSError):
        staging.rmdir()


def find_target_excel_file(
    file_type: str, download_dir: str, work_dir: str, months: tuple[str, str] | None = None
) -> str:
    """
    Finds and copies a target Excel file (overtime approval or monthly aggregate)
    from the download directory to the working directory for the previous month.

    It identifies .xls files based on predefined prefixes and the current month.
    The most recently modified one is copied to a directory named after the
    previous month, with a standardized target filename. The copy of an earlier
    run is replaced.

    Args:
        file_type (str): A key of SOURCE_FILES.
        download_dir (str): Directory where downloaded Excel files are located.
        work_dir (str): Directory where processed files will be saved.
        months: Download and reporting months at the start of the run.

    Raises:
        FileNotFoundError: If there is no download of this month.
    """
    now_month, prev_month = months or get_current_and_previous_month()
    file_start, target_filename = SOURCE_FILES[file_type]
    work_dir = os.path.join(work_dir, prev_month)
    os.makedirs(work_dir, exist_ok=True)

    downloads = [
        os.path.join(download_dir, filename)
        for filename in os.listdir(download_dir)
        if filename.startswith(file_start + now_month)
        and filename.lower().endswith(".xls")
        and os.path.isfile(os.path.join(download_dir, filename))
    ]
    if downloads:
        save_path = os.path.join(work_dir, f"{target_filename}{prev_month}).xls")
        with staged_output(save_path) as temporary:
            shutil.copyfile(max(downloads, key=os.path.getmtime), temporary)
            # Versions before 0.1.4 also copied the mode, so the old copy may be read-only.
            if os.path.exists(save_path) and not os.access(save_path, os.W_OK):
                os.chmod(save_path, os.stat(save_path).st_mode | stat.S_IWUSR)
        return save_path

    raise FileNotFoundError(f"No {file_type} file found for {now_month}")


def convert_xls_to_xlsx(xls_file: str) -> str:
    """
    Converts an .xls file to .xlsx format using pandas.

    Args:
        xls_file (str): Path to the input .xls file.

    Returns:
        str: Path to the created .xlsx file.

    Raises:
        ValueError: If the file is not a readable workbook.
    """
    try:
        df = pd.read_excel(xls_file, engine="xlrd", dtype=object, keep_default_na=False)
    except OSError:
        raise
    except Exception as e:
        # The parser's text may quote the first bytes of the file.
        raise ValueError(f"엑셀 파일을 읽지 못했습니다 ({type(e).__name__}).") from e

    # The summary reads integer text directly, but needs numbers for decimal
    # or scientific notation. Leave codes, "0034 : 01" and literal N/A intact.
    for column in ("초과근무인정시간", "출근근무일수"):
        if column in df:
            values = df[column]
            numbers = pd.to_numeric(values, errors="coerce")
            decimal = values.astype(str).str.contains(r"[.eE]")
            df[column] = values.mask(decimal & numbers.notna(), numbers)

    xlsx_file = os.path.splitext(xls_file)[0] + ".xlsx"

    with (
        staged_output(xlsx_file) as temporary,
        pd.ExcelWriter(temporary, engine="openpyxl") as writer,
    ):
        df.to_excel(writer, index=False)
        # xlrd returns values. Keep text that openpyxl inferred as a formula or error.
        for row in writer.book.active.iter_rows():
            for cell in row:
                if cell.data_type in ("f", "e"):
                    cell.data_type = "s"

    return xlsx_file


@contextmanager
def create_meal_expense_file(file_path: str) -> Iterator[str]:
    """Publish the review copy only after filtering and counting succeed."""
    folder, filename = os.path.split(file_path)
    review_name = filename.replace(TARGET_OVERTIME_APPROVAL_FILENAME, "매식비(", 1)
    review_path = os.path.join(folder, review_name)
    # The copy goes to a temporary file, so shutil cannot detect this collision.
    if os.path.exists(review_path) and os.path.samefile(file_path, review_path):
        raise shutil.SameFileError("매식비 검토 파일과 초과근무 원본이 같은 파일입니다.")
    with staged_output(review_path) as temporary:
        yield shutil.copy(file_path, temporary)
