"""Outcome of a checker run, passed by value to the HWPX ledger and the summary."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from .display import print_error

# (report base, finding suffix), the same pair that names the finding workbook.
Finding = tuple[str, str]


@dataclass
class CheckerResult:
    """What a checker inspected and found.

    ``outcomes`` maps each completed check to whether it detected anything. A check
    that could not run is absent from it and listed in ``not_run`` with the reason,
    so "not inspected" is never read as "nothing found".
    """

    record_count: int = 0
    outcomes: dict[Finding, bool] = field(default_factory=dict)
    not_run: list[str] = field(default_factory=list)

    @classmethod
    def skipped(cls, item: str, reason: str) -> CheckerResult:
        """Result of a checker that could not inspect anything."""
        return cls(not_run=[f"{item}: {reason}"])

    def record(
        self, finding: Finding, description: str, check: Callable[[], bool]
    ) -> None:
        """Run one check; a failure affects this check only."""
        try:
            self.outcomes[finding] = check()
        except Exception as e:
            print_error(f"'{description}' 검사 중 오류 발생: {e}")
            self.not_run.append(f"{description}: {e}")

    def add(self, other: CheckerResult) -> None:
        """Merge another checker's result into this one."""
        self.record_count += other.record_count
        self.outcomes.update(other.outcomes)
        self.not_run.extend(other.not_run)
