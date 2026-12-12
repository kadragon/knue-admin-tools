"""
Includes functions for processing overtime data, such as checking pay conditions,
counting overtime instances, and preparing data for official reports.
"""
import logging
from typing import Dict, List
import datetime

import openpyxl
from rich import get_console

from utils.file_utils import create_meal_expense_file

logging.basicConfig(level=logging.INFO)
console = get_console()


def process_overtime_approval(overtime_xlsx: str) -> Dict[str, int]:
    """Filter the review copy and count the same rows for the official report."""
    review_file = create_meal_expense_file(overtime_xlsx)
    console.print("[green]✓[/green] 초과근무 검토 완료")

    book = openpyxl.load_workbook(review_file)
    sheet = book[book.sheetnames[0]]
    meal_column = next((cell.column for cell in sheet[1] if cell.value == "매식비"), None)
    if meal_column is None:
        print("❌ '매식비'라는 헤더가 없습니다.")
    else:
        for row in range(sheet.max_row, 1, -1):
            if sheet.cell(row, meal_column).value == "X":
                sheet.delete_rows(row)
        book.save(review_file)
    console.print("[green]✓[/green] 초과근무 조교 / 사전보고 등 검토 완료")

    counts = _count_by_name(sheet, review_file)
    console.print("[green]✓[/green] 초과근무 월집계 파일 생성 완료")
    return counts


def _count_by_name(sheet, filename: str) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for row in sheet.iter_rows(min_row=2, values_only=True):
        value = row[7]
        if not isinstance(value, datetime.datetime):
            logging.warning(
                f"[overtimeCnt] 잘못된 날짜 데이터: {value} (타입: {type(value)}) "
                f"엑셀 파일: {filename}"
            )

        value = row[5]
        if isinstance(value, str):
            counts[value] = counts.get(value, 0) + 1
        else:
            logging.warning(
                f"[overtimeCnt] 잘못된 이름 데이터: {value} (타입: {type(value)}) "
                f"엑셀 파일: {filename}"
            )

    return counts


def officialDataMaker(
    filename: str, overtimeNameCnt: Dict[str, int], official_data_names: List[str]
) -> None:
    """
    Reads an overtime monthly aggregate file and combines it with overtime counts
    to print a summary for specific individuals provided via ``official_data_names``.

    Args:
        filename (str): Path to the overtime monthly aggregate Excel file.
        overtimeNameCnt (Dict[str, int]): Dictionary mapping names to overtime counts.
        official_data_names (List[str]): Names to include in the summary.
    """
    wb = openpyxl.load_workbook(filename)
    ws = wb[wb.sheetnames[0]]

    data = {}

    # 헤더에서 필요한 컬럼 인덱스 찾기
    header_map = {}
    for col_idx in range(1, ws.max_column + 1):
        header_value = ws.cell(row=1, column=col_idx).value
        if header_value in ['성명', '초과근무인정시간', '출근근무일수']:
            header_map[header_value] = col_idx

    if '성명' not in header_map:
        logging.warning("'성명' 헤더를 찾을 수 없습니다.")
        return
    if '초과근무인정시간' not in header_map:
        logging.warning("'초과근무인정시간' 헤더를 찾을 수 없습니다.")
        return
    if '출근근무일수' not in header_map:
        logging.warning("'출근근무일수' 헤더를 찾을 수 없습니다.")
        return

    name_col = header_map['성명']
    overtime_col = header_map['초과근무인정시간']
    attendance_col = header_map['출근근무일수']

    # 데이터는 행 3부터 시작 (행 1: 헤더, 행 2: 서브헤더)
    row_len = ws.max_row
    for i in range(3, row_len + 1):  # 합계 행 제외
        name = ws.cell(row=i, column=name_col).value
        if not name or name == "합계" or name == "총":
            continue

        # 초과근무인정시간
        overtime_value = ws.cell(row=i, column=overtime_col).value
        # 출근근무일수
        attendance_value = ws.cell(row=i, column=attendance_col).value
        
        # 초과근무시간 파싱
        overtime_hours = 0
        if overtime_value:
            try:
                # Handles "34" and "0034 : 01" formats
                overtime_str = str(overtime_value).split(':')[0].strip()
                if overtime_str:
                    overtime_hours = int(overtime_str)
            except ValueError:
                logging.warning(f"Could not parse overtime value '{overtime_value}' for name '{name}'.")

        # 출근근무일수 파싱
        attendance_days = 0
        if attendance_value:
            try:
                attendance_days = int(attendance_value)
            except (ValueError, TypeError):
                logging.warning(f"Could not parse attendance days value '{attendance_value}' for name '{name}'.")
        
        data[name] = [overtime_hours, attendance_days]

    print("\n%s | %s | %s | %s" %
          ("성명", "초과", "출근", "매식비"))

    for name in official_data_names:
        overtime_count = overtimeNameCnt.get(name, 0)
        overtime_hours, attendance_days = data.get(name, [0, 0])
        print("%s | %2d | %2d | %2d" %
              (name, overtime_hours, attendance_days, overtime_count))

    print("\n")
