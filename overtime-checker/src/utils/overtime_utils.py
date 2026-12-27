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
    with create_meal_expense_file(overtime_xlsx) as review_file:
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

        counts = _count_by_name(sheet)
    console.print("[green]✓[/green] 초과근무 월집계 파일 생성 완료")
    return counts


def _count_by_name(sheet) -> Dict[str, int]:
    # Retain the positional F/H defaults for exports without these labels.
    columns = {cell.value: cell.column - 1 for cell in sheet[1]}
    name_index = columns.get("성명", 5)
    date_index = columns.get("일자", 7)
    if name_index >= sheet.max_column:
        raise ValueError("초과근무승인 파일에서 성명 열을 찾을 수 없습니다.")
    counts: Dict[str, int] = {}
    for number, row in enumerate(sheet.iter_rows(min_row=2, values_only=True), start=2):
        value = row[date_index] if date_index < len(row) else None
        if not isinstance(value, datetime.datetime):
            logging.warning(
                f"[overtimeCnt] 매식비 파일 행 {number}: 잘못된 날짜 데이터 (타입: {type(value)})"
            )

        value = row[name_index]
        if isinstance(value, str):
            counts[value] = counts.get(value, 0) + 1
        else:
            logging.warning(
                f"[overtimeCnt] 매식비 파일 행 {number}: 잘못된 이름 데이터 (타입: {type(value)})"
            )

    return counts


def officialDataMaker(
    filename: str, overtimeNameCnt: Dict[str, int], official_data_names: List[str]
) -> None:
    """
    Reads an overtime monthly aggregate file and combines it with overtime counts
    to print a summary for specific individuals provided via ``official_data_names``.

    The files are joined by name only, so a name with no monthly row or with
    several gets a notice instead of figures.

    Args:
        filename (str): Path to the overtime monthly aggregate Excel file.
        overtimeNameCnt (Dict[str, int]): Dictionary mapping names to overtime counts.
        official_data_names (List[str]): Names to include in the summary.

    Raises:
        ValueError: If a required header is missing.
    """
    wb = openpyxl.load_workbook(filename)
    ws = wb[wb.sheetnames[0]]

    data: Dict[str, List[List[int]]] = {}

    # 헤더에서 필요한 컬럼 인덱스 찾기
    header_map = {}
    for col_idx in range(1, ws.max_column + 1):
        header_value = ws.cell(row=1, column=col_idx).value
        if header_value in ['성명', '초과근무인정시간', '출근근무일수']:
            header_map[header_value] = col_idx

    missing = [
        f"'{header}'"
        for header in ('성명', '초과근무인정시간', '출근근무일수')
        if header not in header_map
    ]
    if missing:
        raise ValueError(f"초과근무월집계 파일에서 {', '.join(missing)} 헤더를 찾을 수 없습니다.")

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
                logging.warning(f"초과근무월집계 파일 행 {i}: 초과근무인정시간을 읽을 수 없습니다.")

        # 출근근무일수 파싱
        attendance_days = 0
        if attendance_value:
            try:
                attendance_days = int(attendance_value)
            except (ValueError, TypeError):
                logging.warning(f"초과근무월집계 파일 행 {i}: 출근근무일수를 읽을 수 없습니다.")
        
        data.setdefault(name, []).append([overtime_hours, attendance_days])

    print("\n%s | %s | %s | %s" %
          ("성명", "초과", "출근", "매식비"))

    for name in official_data_names:
        overtime_count = overtimeNameCnt.get(name, 0)
        rows = data.get(name)
        if rows is None:
            print(f"{name} | ⚠️ 월집계에 이 성명의 행이 없습니다. "
                  "입력한 이름과 원본 파일을 확인해 주세요.")
            continue
        if len(rows) > 1:
            print(f"{name} | ⚠️ 월집계에 성명이 같은 행이 {len(rows)}개 있어 "
                  "합치지 않았습니다. 원본 파일에서 직접 확인해 주세요.")
            continue
        overtime_hours, attendance_days = rows[0]
        print("%s | %2d | %2d | %2d" %
              (name, overtime_hours, attendance_days, overtime_count))

    print("\n")
