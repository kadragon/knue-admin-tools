"""
This module handles styled output to the terminal using the rich library.
It provides centralized functions for outputting headers, results,
summaries, error messages, etc.
"""

import sys
from collections.abc import Sequence

from rich.console import Console
from rich.markup import escape
from rich.panel import Panel
from rich.text import Text

# 전역 콘솔 객체 생성
# legacy_windows=False to ensure proper Unicode support in PyInstaller builds
# force_terminal only in frozen (PyInstaller) builds to prevent cell_len issues
_is_frozen = getattr(sys, "frozen", False)
console = Console(markup=True, legacy_windows=False, force_terminal=_is_frozen)


def print_header(title: str) -> None:
    """Prints the program's main header."""
    console.rule(f"[bold cyan]{title}[/bold cyan]", style="cyan")


def print_checker_header(title: str) -> None:
    """Prints the header for each checker."""
    console.print(Text(f"\n--- {title} 검사 ---", style="bold yellow"), justify="left")


def print_result(
    is_detected: bool, description: str, filename: str | None = None
) -> None:
    """
    Outputs the inspection result in [Good] or [Detected] format.
    If detected, also outputs the related filename.
    """
    if is_detected:
        status = Text("[검출]", style="bold red")
        message = f"{description} -> 저장 파일: {filename}"
    else:
        status = Text("[양호]", style="bold green")
        message = description

    console.print(f"  {status} {message}")


def print_summary(
    folder_path: str,
    total_count: int | None = None,
    not_run: Sequence[str] = (),
    failed_outputs: Sequence[str] = (),
) -> None:
    """List skipped checks and failed output formats separately."""
    summary_text = ""

    if not_run:
        items = "\n".join(f"- {escape(item)}" for item in not_run)
        summary_text = (
            "[bold red]점검하지 못한 항목이 있습니다. "
            "점검 대장에 해당 칸이 있으면 비워 두었으니 "
            "확인 후 직접 표시해 주세요.[/bold red]\n"
            f"{items}\n\n"
        )
    if failed_outputs:
        summary_text += (
            f"[bold red]파일 생성 실패: {', '.join(failed_outputs)}[/bold red]\n\n"
        )
    if not summary_text:
        summary_text = "[bold green]모든 작업이 완료되었습니다.[/bold green]\n\n"

    if total_count is not None:
        summary_text += f"붙임2, 3, 4 원본 데이터 건수 합계: {total_count}건\n\n"

    summary_text += "최종 결과는 아래 폴더를 확인해주세요.\n"
    summary_text += f"[underline blue]{folder_path}[/underline blue]"

    console.print(
        Panel(
            summary_text,
            title=f"[bold]{'작업 결과' if failed_outputs else '작업 완료'}[/bold]",
            border_style="red" if not_run or failed_outputs else "green",
        )
    )


def print_error(message: str) -> None:
    """Outputs an error message."""
    console.print(f"[bold red]오류:[/bold red] {message}")


def print_info(message: str) -> None:
    """Outputs a simple information message."""
    console.print(f"[cyan]▶[/cyan] {message}")


def print_zip_header() -> None:
    """Outputs the compression task header."""
    console.print(Text("\n--- 압축 작업 시작 ---", style="bold yellow"), justify="left")


def print_zip_result(zip_name: str, num_files: int) -> None:
    """Outputs the compression task result."""
    console.print(
        f"  [bold green]OK[/bold green] {zip_name} 생성 ({num_files}개 파일 포함)"
    )


def print_zip_warning(prefix: str) -> None:
    """Outputs a warning when there are no files to compress."""
    console.print(f"  [yellow]WARNING[/yellow] {prefix}로 시작하는 파일 없음")
