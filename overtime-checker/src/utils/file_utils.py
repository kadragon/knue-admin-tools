"""
Contains utility functions for file system operations like finding, copying, and converting files.
"""
import os
import shutil
import stat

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


def find_target_excel_file(file_type: str, download_dir: str, work_dir: str) -> str:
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

    Raises:
        FileNotFoundError: If there is no download of this month.
    """
    now_month, prev_month = get_current_and_previous_month()
    file_start, target_filename = SOURCE_FILES[file_type]
    work_dir = os.path.join(work_dir, prev_month)
    os.makedirs(work_dir, exist_ok=True)

    downloads = [
        os.path.join(download_dir, filename)
        for filename in os.listdir(download_dir)
        if filename.startswith(file_start + now_month)
        and filename.lower().endswith(".xls")
    ]
    if downloads:
        save_path = os.path.join(work_dir, f"{target_filename}{prev_month}).xls")
        # Versions before 0.1.4 also copied the mode, so the old copy may be read-only.
        if os.path.exists(save_path) and not os.access(save_path, os.W_OK):
            os.chmod(save_path, os.stat(save_path).st_mode | stat.S_IWUSR)
        shutil.copyfile(max(downloads, key=os.path.getmtime), save_path)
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

    with pd.ExcelWriter(xlsx_file, engine="openpyxl") as writer:
        df.to_excel(writer, index=False)
        # xlrd returns values. Keep text that openpyxl inferred as a formula or error.
        for row in writer.book.active.iter_rows():
            for cell in row:
                if cell.data_type in ("f", "e"):
                    cell.data_type = "s"

    return xlsx_file


def create_meal_expense_file(file_path: str) -> str:
    """
    Creates a copy of an overtime details file to be used as a meal expense file.

    The new file is named by replacing "초과근무내역" (overtime details) with
    "매식비" (meal expenses) in the original filename.

    Args:
        file_path (str): The path to the source overtime details file (usually .xlsx).

    Returns:
        str: The path to the newly created meal expense file.
    """
    folder, filename = os.path.split(file_path)
    review_name = filename.replace(TARGET_OVERTIME_APPROVAL_FILENAME, "매식비(", 1)
    return shutil.copy(file_path, os.path.join(folder, review_name))
