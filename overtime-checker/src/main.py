from utils.date_utils import get_current_and_previous_month
from utils.overtime_utils import process_overtime_approval, officialDataMaker
from utils.file_utils import (
    find_target_excel_file,
    convert_xls_to_xlsx,
)
from typing import List

from rich import get_console
from rich.progress import Progress, SpinnerColumn, TextColumn

console = get_console()


def find_and_convert_excel(
    keyword: str, download_dir: str, work_dir: str, months: tuple[str, str]
) -> str:
    original = find_target_excel_file(keyword, download_dir, work_dir, months)
    console.print(f"[green]✓[/green] {keyword} 파일 찾기 완료")

    converted = convert_xls_to_xlsx(original)
    console.print(f"[green]✓[/green] {keyword} 엑셀 변환 완료")

    return converted


def generate_official_data(monthly_xlsx: str, count_data: dict, names: List[str]) -> None:
    officialDataMaker(monthly_xlsx, count_data, names)
    console.print("[green]✓[/green] 공문 데이터 생성 완료")


def main(
    download_dir: str,
    work_dir: str,
    official_data_names_str: str,
) -> None:
    console.print("\n[bold cyan]📋 초과근무승인 파일 처리를 시작합니다.[/bold cyan]\n")

    months = get_current_and_previous_month()
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=False,
    ) as progress:
        # 1. 초과근무승인 파일 찾기 → 변환
        task = progress.add_task("[cyan]1/4 초과근무승인 파일 처리 중...", total=None)
        approval_xlsx = find_and_convert_excel("초과근무승인", download_dir, work_dir, months)
        progress.remove_task(task)

        # 2. 초과근무 승인 파일 처리 (검토 → 월집계)
        task = progress.add_task("[cyan]2/4 초과근무 검토 및 집계 중...", total=None)
        count_data = process_overtime_approval(approval_xlsx)
        progress.remove_task(task)

        # 3. 초과근무월집계 파일 찾기 → 변환
        task = progress.add_task("[cyan]3/4 초과근무월집계 파일 처리 중...", total=None)
        monthly_xlsx = find_and_convert_excel("초과근무월집계", download_dir, work_dir, months)
        progress.remove_task(task)

        # 4. 공문 데이터 생성
        task = progress.add_task("[cyan]4/4 공문 데이터 생성 중...", total=None)
        names = [name.strip() for name in official_data_names_str.split(',') if name.strip()]
        generate_official_data(monthly_xlsx, count_data, names)
        progress.remove_task(task)

    console.print()


if __name__ == "__main__":
    raise RuntimeError(
        "This script should be run via an external interface that supplies arguments.")
