"""Generate HWPX inspection report by filling a template with dynamic values.

HWPX files are ZIP archives containing XML. This module reads a
template, modifies ``Contents/section0.xml`` to replace placeholder text and set
checkboxes, then writes the result to a new ZIP.
"""

from __future__ import annotations

import os
import re
import tempfile
import zipfile
from collections.abc import Mapping
from datetime import date
from typing import Literal

from . import config as cfg
from .results import Finding

# Checkbox text patterns
_NORMAL = "☑정상 / □ 비정상"
_ABNORMAL = "□정상 / ☑ 비정상"
_YU = "☑ 유 / □ 무"
_MU = "□ 유 / ☑ 무"
# Left for the inspector to fill in when the check could not run
_NORMAL_ABNORMAL_BLANK = "□정상 / □ 비정상"
_YU_MU_BLANK = "□ 유 / □ 무"


def _date_text(day: date) -> str:
    return f"{day.year}. {day.month}. {day.day}."


def _count_text(count: int) -> str:
    return f"{count:,}"


def _month_text(yyyymm: str) -> str:
    return f"({int(yyyymm[:4])}년 {int(yyyymm[4:])}월) "


# Values the template's section0.xml was saved with; the texts must keep matching it
_TEMPLATE_DATE = _date_text(date(2026, 4, 1))
_TEMPLATE_LOG_COUNT = _count_text(123456)
_TEMPLATE_MONTH = _month_text("202603")
# Match the whole sample count, even when a larger count shares its digits.
_RE_LOG_COUNT = re.compile(rf"(?<!\d,)(?<!\d){_TEMPLATE_LOG_COUNT}(?!\d|,\d)")

# Regex that matches either form of each checkbox type
_RE_NORMAL_ABNORMAL = re.compile(r"[☑□]정상 / [☑□] 비정상")
_RE_YU_MU = re.compile(r"[☑□] 유 / [☑□] 무")

_OFF_HOURS = (cfg.LOGIN_CHECK_REPORT_BASE, cfg.LOGIN_REPORT_OFF_HOURS_SUFFIX)
_HOLIDAY = (cfg.LOGIN_CHECK_REPORT_BASE, cfg.LOGIN_REPORT_HOLIDAY_SUFFIX)
_IP_SWITCH = (cfg.LOGIN_CHECK_REPORT_BASE, cfg.LOGIN_REPORT_IP_SWITCH_SUFFIX)
_VIEWS = (
    cfg.PERSONAL_INFO_REPORT_BASE,
    cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_VIEWS_SUFFIX,
)
_SAVES = (
    cfg.PERSONAL_INFO_REPORT_BASE,
    cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_SAVES_SUFFIX,
)
_DOWNLOAD_COUNT = (
    cfg.DOWNLOAD_REASON_REPORT_BASE,
    cfg.DOWNLOAD_REASON_HIGH_DOWNLOAD_COUNT_SUFFIX,
)
_DOWNLOAD_FREQ = (
    cfg.DOWNLOAD_REASON_REPORT_BASE,
    cfg.DOWNLOAD_REASON_HIGH_FREQUENCY_SUFFIX,
)
_DOWNLOAD_OFF_HOURS = (
    cfg.DOWNLOAD_REASON_REPORT_BASE,
    cfg.DOWNLOAD_REASON_OFF_HOURS_SUFFIX,
)
_INVALID_REASON = (
    cfg.DOWNLOAD_REASON_REPORT_BASE,
    cfg.DOWNLOAD_REASON_INVALID_REASON_SUFFIX,
)

# "blank" reserves a box for manual review. None always marks it normal.
_NORMAL_ABNORMAL_MAP: dict[int, Finding | Literal["blank"] | None] = {
    0: (cfg.NCMARM001_REPORT_BASE, cfg.NCMARM001_UNAUTHORIZED_GRANT_SUFFIX),
    1: None,
    2: None,
    3: None,
    4: None,
    5: _OFF_HOURS,
    6: _OFF_HOURS,
    7: _OFF_HOURS,
    8: _HOLIDAY,
    9: None,
    10: None,
    11: _IP_SWITCH,
    12: "blank",
    13: "blank",
    14: _VIEWS,
    15: _SAVES,
    16: _DOWNLOAD_COUNT,
    17: None,
    18: _IP_SWITCH,
}

_YU_MU_MAP: dict[int, Finding | None] = {
    0: _DOWNLOAD_COUNT,
    1: _DOWNLOAD_FREQ,
    2: _DOWNLOAD_OFF_HOURS,
    3: _INVALID_REASON,
}


def _check_template(xml: str, filename: str) -> None:
    """Raise ValueError unless the template has every text and box to replace."""
    problems = [
        f"'{text}' 없음"
        for text in (_TEMPLATE_DATE, _TEMPLATE_MONTH)
        if text not in xml
    ]
    if not _RE_LOG_COUNT.search(xml):
        problems.append(f"'{_TEMPLATE_LOG_COUNT}' 없음")
    for label, pattern, expected in (
        ("정상/비정상", _RE_NORMAL_ABNORMAL, len(_NORMAL_ABNORMAL_MAP)),
        ("유/무", _RE_YU_MU, len(_YU_MU_MAP)),
    ):
        count = len(pattern.findall(xml))
        if count != expected:
            problems.append(f"{label} 칸 {count}개({expected}개 필요)")
    if problems:
        raise ValueError(
            f"'{filename}' 파일은 점검 대장 서식과 다릅니다: {', '.join(problems)}. "
            "이미 작성된 대장이나 수정한 서식이 아닌 원본 서식을 사용해 주세요."
        )


def _replace_checkboxes(
    xml: str,
    pattern: re.Pattern[str],
    mapping: Mapping[int, Finding | Literal["blank"] | None],
    outcomes: Mapping[Finding, bool],
    true_text: str,
    false_text: str,
    blank_text: str,
) -> str:
    """Replace checkbox occurrences; a finding without an outcome stays blank."""
    occurrence_idx = 0

    def _replacer(match: re.Match[str]) -> str:
        nonlocal occurrence_idx
        idx = occurrence_idx
        occurrence_idx += 1
        finding = mapping.get(idx)
        if finding == "blank":
            return blank_text
        if finding is None:
            return false_text  # "always normal" / "always 무"
        detected = outcomes.get(finding)
        if detected is None:
            return blank_text
        return true_text if detected else false_text

    return pattern.sub(_replacer, xml)


def generate_hwpx_report(
    template_path: str,
    output_path: str,
    inspection_date: date,
    log_count: int,
    prev_month: str,
    outcomes: Mapping[Finding, bool],
) -> None:
    """Generate a filled HWPX report from a template.

    The file appears at ``output_path`` only when it was written completely.

    Args:
        template_path: Path to the HWPX template file.
        output_path: Path where the generated HWPX will be written.
        inspection_date: Day of the inspection.
        log_count: Total access log count to display.
        prev_month: Inspected month as YYYYMM.
        outcomes: Completed checks and whether each detected anything. Boxes of
            checks missing from it are left blank.

    Raises:
        ValueError: The template lacks a sample value or has other box counts.
    """
    # Step 1: Read the template
    with zipfile.ZipFile(template_path, "r") as zin:
        xml = zin.read("Contents/section0.xml").decode("utf-8")
        all_names = zin.namelist()
        section = "Contents/section0.xml"
        other_files = {name: zin.read(name) for name in all_names if name != section}

    _check_template(xml, os.path.basename(template_path))

    # Step 2: Text replacements
    xml = xml.replace(_TEMPLATE_DATE, _date_text(inspection_date))
    xml = _RE_LOG_COUNT.sub(_count_text(log_count), xml)
    xml = xml.replace(_TEMPLATE_MONTH, _month_text(prev_month))

    # Step 3: Checkbox replacements - 정상/비정상
    xml = _replace_checkboxes(
        xml,
        _RE_NORMAL_ABNORMAL,
        _NORMAL_ABNORMAL_MAP,
        outcomes,
        true_text=_ABNORMAL,
        false_text=_NORMAL,
        blank_text=_NORMAL_ABNORMAL_BLANK,
    )

    # Step 4: Checkbox replacements - 유/무
    xml = _replace_checkboxes(
        xml,
        _RE_YU_MU,
        _YU_MU_MAP,
        outcomes,
        true_text=_YU,
        false_text=_MU,
        blank_text=_YU_MU_BLANK,
    )

    # Step 5: Write a staged file, then move it to the output path
    with tempfile.TemporaryDirectory(dir=os.path.dirname(output_path) or ".") as tmp:
        staged = os.path.join(tmp, "ledger.hwpx")
        with zipfile.ZipFile(staged, "w", zipfile.ZIP_DEFLATED) as zout:
            for name, data in other_files.items():
                zout.writestr(name, data)
            zout.writestr("Contents/section0.xml", xml.encode("utf-8"))
        os.replace(staged, output_path)
