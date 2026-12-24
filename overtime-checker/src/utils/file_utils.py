"""
Contains utility functions for file system operations like finding, copying, and converting files.
"""
import os
import shutil
import stat
from typing import Tuple

import pandas as pd

from utils.date_utils import get_current_and_previous_month


OVERTIME_APPROVAL_FILE_START = "초과근무승인(서무용)_"
OVERTIME_MONTHLY_AGGREGATE_FILE_START = "초과근무월집계_"
TARGET_OVERTIME_APPROVAL_FILENAME = "초과근무내역("
TARGET_OVERTIME_MONTHLY_AGGREGATE_FILENAME = "초과근무월집계("


def find_target_excel_file(file_type: str, download_dir: str, work_dir: str) -> str:
    """
    Finds and copies a target Excel file (overtime approval or monthly aggregate)
    from the download directory to the working directory for the previous month.

    It identifies .xls files based on predefined prefixes and the current month.
    The most recently modified one is copied to a directory named after the
    previous month, with a standardized target filename. The copy of an earlier
    run is replaced.

    Args:
        file_type (str): The type of file to find. Expected values are
            "초과근무승인" (overtime approval) or "초과근무월집계" (monthly
            overtime aggregate).
        download_dir (str): Directory where downloaded Excel files are located.
        work_dir (str): Directory where processed files will be saved.
    """
    if not download_dir:
        raise ValueError("A download directory must be provided.")
    if not work_dir:
        raise ValueError("A work directory must be provided.")

    now_month, prev_month = get_current_and_previous_month()

    file_info: Tuple[str, str] = {
        "초과근무승인": (OVERTIME_APPROVAL_FILE_START, TARGET_OVERTIME_APPROVAL_FILENAME),
        "초과근무월집계": (OVERTIME_MONTHLY_AGGREGATE_FILE_START, TARGET_OVERTIME_MONTHLY_AGGREGATE_FILENAME)
    }.get(file_type, ("", ""))

    if not file_info[0]:
        raise ValueError(f"Invalid file_name: {file_type}")

    file_start, target_filename = file_info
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

    # The original code returns an Exception object, which is unconventional.
    # Typically, one would raise FileNotFoundError or return None.
    # For now, maintaining original behavior. A custom exception class would be better.
    # Consider changing this to: raise FileNotFoundError(f"No {file_type} file found for month {now_month}")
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
        df = pd.read_excel(xls_file, engine='xlrd')
    except OSError:
        raise
    except Exception as e:
        # The parser's text may quote the first bytes of the file.
        raise ValueError(f"엑셀 파일을 읽지 못했습니다 ({type(e).__name__}).") from e
    xlsx_file = xls_file.replace(".xls", ".xlsx")

    df.to_excel(xlsx_file, index=False, engine='openpyxl')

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
    meal_expense_filename = file_path.replace(
        # Using constant for source part
        TARGET_OVERTIME_APPROVAL_FILENAME, "매식비(")
    # Ensure the target name is also constructed consistently if needed, or ensure "매식비" is the final desired string
    return shutil.copy(file_path, meal_expense_filename)
