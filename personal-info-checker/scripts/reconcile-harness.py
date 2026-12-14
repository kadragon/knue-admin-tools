#!/usr/bin/env python3
"""Archive completed sprint notes without modifying the GitHub task queue."""

import re
import sys
from datetime import date
from pathlib import Path

TASKS = Path("tasks.md")
CHANGELOG = Path("CHANGELOG.md")


def read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def tasks_field(content: str, field: str) -> str | None:
    """Extract a single-line field value, e.g. 'status: active' → 'active'."""
    match = re.search(
        rf"^{re.escape(field)}:\s*(.+)", content, re.MULTILINE | re.IGNORECASE
    )
    return match.group(1).strip() if match else None


def tasks_title(content: str) -> str:
    match = re.search(r"^#\s+(.+)", content, re.MULTILINE)
    return match.group(1).strip() if match else "untitled sprint"


def sprint_summary(content: str) -> str:
    """Extract Acceptance Criteria or use a short default summary."""
    match = re.search(
        r"Acceptance Criteria[:\s]+(.*?)(?=\n#|\Z)",
        content,
        re.DOTALL | re.IGNORECASE,
    )
    if match:
        return match.group(1).strip()[:120].replace("\n", " ")
    return "sprint completed"


def unfinished_items(content: str) -> list[str]:
    """Return unchecked sprint items that need filing in the GitHub task queue."""
    return re.findall(r"^\s*-\s*\[\s\].+", content, re.MULTILINE)


def append_changelog(title: str, summary: str) -> None:
    if CHANGELOG.exists():
        entry = f"\n## {date.today()} — {title}\n\n{summary}\n"
        with CHANGELOG.open("a", encoding="utf-8") as changelog:
            changelog.write(entry)


def main() -> None:
    tasks_content = read(TASKS)
    if tasks_content is None:
        print("No active sprint; queue is GitHub issues labeled task-queue.")
        return

    raw_status = tasks_field(tasks_content, "status")
    status = raw_status.lower() if raw_status else None
    title = tasks_title(tasks_content)

    if status in ("active", "evaluating"):
        print(f"Sprint active: {title}")
    elif status == "done":
        feedback = tasks_field(tasks_content, "Evaluator Feedback")
        if feedback:
            print(f"Evaluator feedback to carry into the GitHub issue: {feedback}")
        pending = unfinished_items(tasks_content)
        if pending:
            print("Unfinished items to file as task-queue issues:")
            for item in pending:
                print(item)
        append_changelog(title, sprint_summary(tasks_content))
        TASKS.unlink()
        print(
            f"Sprint '{title}' done. tasks.md removed; its PR should close the issue."
        )
    elif status == "failed":
        feedback = tasks_field(tasks_content, "Evaluator Feedback")
        if feedback:
            print(f"Evaluator feedback to carry into the GitHub issue: {feedback}")
        pending = unfinished_items(tasks_content)
        if pending:
            print("Unfinished items to file as task-queue issues:")
            for item in pending:
                print(item)
        TASKS.unlink()
        print(
            f"Sprint '{title}' failed. tasks.md removed; the GitHub issue remains open."
        )
    else:
        shown = raw_status if raw_status is not None else "missing"
        print(
            f"tasks.md has unknown status '{shown}' -- leaving intact. "
            "Fix the 'status:' line (active|evaluating|done|failed).",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
