"""Tests for HWPX report generation (Phase 2: text replacement, Phase 3: checkboxes)."""

from __future__ import annotations

import re
import zipfile
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest

from src import config as cfg
from src import main
from src.hwpx_writer import generate_hwpx_report
from src.results import CheckerResult
from src.utils import CheckSpec, run_pipeline

# Template default values (must match _TEMPLATE_* constants in hwpx_writer.py)
_TEMPLATE_DATE = "2026. 4. 1."
_TEMPLATE_LOG_COUNT = "123,456"
_TEMPLATE_MONTH_LABEL = "(2026년 3월) "
_NORMAL_CHECKBOX = "☑정상 / □ 비정상"
_MU_CHECKBOX = "□ 유 / ☑ 무"

# The template section0.xml must contain exactly 19 정상/비정상 and 4 유/무 checkboxes.
_SECTION0_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    "<body>"
    f"<p>점검일: {_TEMPLATE_DATE}</p>"
    f"<p>건수: {_TEMPLATE_LOG_COUNT}</p>"
    f"<p>대상월: {_TEMPLATE_MONTH_LABEL}</p>"
    + "".join(f"<p>항목{i}: {_NORMAL_CHECKBOX}</p>" for i in range(19))
    + "".join(f"<p>다운{i}: {_MU_CHECKBOX}</p>" for i in range(4))
    + "</body>"
)


def _write_template(path: Path, xml: str) -> str:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("Contents/section0.xml", xml.encode("utf-8"))
        zf.writestr("mimetype", b"application/hwpx+zip")
    return str(path)


@pytest.fixture()
def template_path(tmp_path):
    """Create a minimal synthetic HWPX template (ZIP with Contents/section0.xml)."""
    return _write_template(tmp_path / "template.hwpx", _SECTION0_XML)


NORMAL = "☑정상 / □ 비정상"
ABNORMAL = "□정상 / ☑ 비정상"
YU_DETECTED = "☑ 유 / □ 무"
MU_NOT_DETECTED = "□ 유 / ☑ 무"


UNAUTHORIZED_GRANT = (
    cfg.NCMARM001_REPORT_BASE,
    cfg.NCMARM001_UNAUTHORIZED_GRANT_SUFFIX,
)
OFF_HOURS = (cfg.LOGIN_CHECK_REPORT_BASE, cfg.LOGIN_REPORT_OFF_HOURS_SUFFIX)
HOLIDAY = (cfg.LOGIN_CHECK_REPORT_BASE, cfg.LOGIN_REPORT_HOLIDAY_SUFFIX)
IP_SWITCH = (cfg.LOGIN_CHECK_REPORT_BASE, cfg.LOGIN_REPORT_IP_SWITCH_SUFFIX)
VIEWS = (
    cfg.PERSONAL_INFO_REPORT_BASE,
    cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_VIEWS_SUFFIX,
)
SAVES = (
    cfg.PERSONAL_INFO_REPORT_BASE,
    cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_SAVES_SUFFIX,
)
DOWNLOAD_COUNT = (
    cfg.DOWNLOAD_REASON_REPORT_BASE,
    cfg.DOWNLOAD_REASON_HIGH_DOWNLOAD_COUNT_SUFFIX,
)
DOWNLOAD_FREQ = (
    cfg.DOWNLOAD_REASON_REPORT_BASE,
    cfg.DOWNLOAD_REASON_HIGH_FREQUENCY_SUFFIX,
)
DOWNLOAD_OFF_HOURS = (
    cfg.DOWNLOAD_REASON_REPORT_BASE,
    cfg.DOWNLOAD_REASON_OFF_HOURS_SUFFIX,
)
INVALID_REASON = (
    cfg.DOWNLOAD_REASON_REPORT_BASE,
    cfg.DOWNLOAD_REASON_INVALID_REASON_SUFFIX,
)


def _outcomes(*detected):
    """Every ledger check completed, with only the given findings detected."""
    clear = (
        UNAUTHORIZED_GRANT,
        OFF_HOURS,
        HOLIDAY,
        IP_SWITCH,
        VIEWS,
        SAVES,
        DOWNLOAD_COUNT,
        DOWNLOAD_FREQ,
        DOWNLOAD_OFF_HOURS,
        INVALID_REASON,
    )
    return dict.fromkeys(clear, False) | dict.fromkeys(detected, True)


def _read_section_xml(hwpx_path: str) -> str:
    with zipfile.ZipFile(hwpx_path, "r") as z:
        return z.read("Contents/section0.xml").decode("utf-8")


def _find_normal_abnormal(xml: str) -> list[str]:
    """Return all 정상/비정상 checkbox texts in order."""
    return re.findall(r"[☑□]정상 / [☑□] 비정상", xml)


def _find_yu_mu(xml: str) -> list[str]:
    """Return all 유/무 checkbox texts in order."""
    return re.findall(r"[☑□] 유 / [☑□] 무", xml)


def _generate(tmp_path, tpl_path, **kwargs):
    """Helper: generate with defaults, return XML string."""
    defaults = {
        "template_path": tpl_path,
        "output_path": str(tmp_path / "output.hwpx"),
        "inspection_date": date(2026, 5, 1),
        "log_count": 200000,
        "prev_month": "202604",
        "outcomes": _outcomes(),
    }
    defaults.update(kwargs)
    generate_hwpx_report(**defaults)
    return _read_section_xml(defaults["output_path"])


# ── Phase 2: Text replacement ──────────────────────────────────────────


class TestTextReplacement:
    def test_date_replacement(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, inspection_date=date(2026, 5, 1))
        assert "2026. 5. 1." in xml
        assert "2026. 4. 1." not in xml

    def test_log_count_replacement(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, log_count=200000)
        assert "200,000" in xml
        assert "123,456" not in xml

    def test_log_count_replacement_leaves_larger_numbers_intact(self, tmp_path):
        xml = _SECTION0_XML.replace("</body>", "<p>1,123,456</p></body>")
        template = _write_template(tmp_path / "count.hwpx", xml)

        filled = _generate(tmp_path, template, log_count=7)

        assert "<p>건수: 7</p>" in filled
        assert "<p>1,123,456</p>" in filled

    def test_month_label_replacement(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, prev_month="202604")
        assert "(2026년 4월) " in xml
        assert "(2026년 3월) " not in xml


# ── Phase 3: Checkbox - 정상/비정상 ─────────────────────────────────────


class TestNormalAbnormalCheckboxes:
    def test_unauthorized_grant_detected(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, outcomes=_outcomes(UNAUTHORIZED_GRANT))
        assert _find_normal_abnormal(xml)[0] == ABNORMAL

    def test_clean_checks_leave_manual_boxes_blank(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, outcomes=_outcomes())
        checkboxes = _find_normal_abnormal(xml)
        assert len(checkboxes) == 19
        for i, cb in enumerate(checkboxes):
            assert cb == (BLANK if i in (12, 13) else NORMAL), f"Occurrence {i}"

    def test_off_hours_true(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, outcomes=_outcomes(OFF_HOURS))
        checkboxes = _find_normal_abnormal(xml)
        for i in (5, 6, 7):
            assert checkboxes[i] == ABNORMAL, f"Occurrence {i}"
        # Others that should stay normal
        for i in (0, 1, 2, 3, 4, 8, 9, 10, 11, 14, 15, 16, 17, 18):
            assert checkboxes[i] == NORMAL, f"Occurrence {i}"

    def test_holiday_true(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, outcomes=_outcomes(HOLIDAY))
        checkboxes = _find_normal_abnormal(xml)
        assert checkboxes[8] == ABNORMAL
        assert checkboxes[7] == NORMAL  # adjacent, should stay normal

    def test_ip_switch_true(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, outcomes=_outcomes(IP_SWITCH))
        checkboxes = _find_normal_abnormal(xml)
        for i in (11, 18):
            assert checkboxes[i] == ABNORMAL, f"Occurrence {i}"
        assert checkboxes[10] == NORMAL
        assert checkboxes[12] == BLANK

    def test_high_volume_views_true(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, outcomes=_outcomes(VIEWS))
        checkboxes = _find_normal_abnormal(xml)
        assert checkboxes[12:14] == [BLANK, BLANK]
        assert checkboxes[14] == ABNORMAL
        assert checkboxes[16] == NORMAL

    def test_high_download_count_true_normal_abnormal(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, outcomes=_outcomes(DOWNLOAD_COUNT))
        checkboxes = _find_normal_abnormal(xml)
        assert checkboxes[12:14] == [BLANK, BLANK]
        assert checkboxes[14] == NORMAL
        assert checkboxes[16] == ABNORMAL

    def test_high_volume_saves_true(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, outcomes=_outcomes(SAVES))
        checkboxes = _find_normal_abnormal(xml)
        assert checkboxes[15] == ABNORMAL
        assert checkboxes[14] == NORMAL
        assert checkboxes[16] == NORMAL


# ── Phase 3: Checkbox - 유/무 ──────────────────────────────────────────


class TestYuMuCheckboxes:
    def test_all_false_all_mu(self, tmp_path, template_path):
        """When all False, all 4 유/무 checkboxes should be 무."""
        xml = _generate(tmp_path, template_path, outcomes=_outcomes())
        checkboxes = _find_yu_mu(xml)
        assert len(checkboxes) == 4
        for i, cb in enumerate(checkboxes):
            assert cb == MU_NOT_DETECTED, f"유/무 occurrence {i} should be 무"

    def test_high_download_count_true_yu_mu(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, outcomes=_outcomes(DOWNLOAD_COUNT))
        checkboxes = _find_yu_mu(xml)
        assert checkboxes[0] == YU_DETECTED
        assert checkboxes[1] == MU_NOT_DETECTED
        assert checkboxes[2] == MU_NOT_DETECTED
        assert checkboxes[3] == MU_NOT_DETECTED

    def test_high_download_freq_true(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, outcomes=_outcomes(DOWNLOAD_FREQ))
        checkboxes = _find_yu_mu(xml)
        assert checkboxes[1] == YU_DETECTED
        assert checkboxes[0] == MU_NOT_DETECTED

    def test_download_off_hours_true(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, outcomes=_outcomes(DOWNLOAD_OFF_HOURS))
        checkboxes = _find_yu_mu(xml)
        assert checkboxes[2] == YU_DETECTED
        assert checkboxes[0] == MU_NOT_DETECTED

    def test_invalid_reason_true(self, tmp_path, template_path):
        xml = _generate(tmp_path, template_path, outcomes=_outcomes(INVALID_REASON))
        checkboxes = _find_yu_mu(xml)
        assert checkboxes[3] == YU_DETECTED
        assert checkboxes[0] == MU_NOT_DETECTED


# ── Output validity ───────────────────────────────────────────────────


class TestOutputValidity:
    def test_output_is_valid_zip(self, tmp_path, template_path):
        output = str(tmp_path / "output.hwpx")
        generate_hwpx_report(
            template_path=template_path,
            output_path=output,
            inspection_date=date(2026, 5, 1),
            log_count=200000,
            prev_month="202604",
            outcomes=_outcomes(),
        )
        assert zipfile.is_zipfile(output)

    def test_read_only_template_gives_a_filled_ledger(self, tmp_path, template_path):
        Path(template_path).chmod(0o444)
        xml = _generate(tmp_path, template_path)
        assert "2026. 5. 1." in xml
        assert "200,000" in xml
        assert _TEMPLATE_DATE not in xml

    def test_failed_write_leaves_no_file(self, tmp_path, template_path, mocker):
        output = tmp_path / "reports" / "ledger.hwpx"
        output.parent.mkdir()
        mocker.patch.object(zipfile.ZipFile, "writestr", side_effect=OSError("full"))
        with pytest.raises(OSError, match="full"):
            _generate(tmp_path, template_path, output_path=str(output))
        assert list(output.parent.iterdir()) == []


# ── Template check ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("old", "new", "problem"),
    [
        (_TEMPLATE_DATE, "2026. 5. 1.", "'2026. 4. 1.' 없음"),
        (_TEMPLATE_LOG_COUNT, "1,123,456", "'123,456' 없음"),
        (_TEMPLATE_LOG_COUNT, "200,000", "'123,456' 없음"),
        (_TEMPLATE_MONTH_LABEL, "(2026년 4월) ", "'(2026년 3월) ' 없음"),
        (
            f"항목11: {_NORMAL_CHECKBOX}",
            "항목11: ☑ 정상 / □ 비정상",
            "정상/비정상 칸 18개(19개 필요)",
        ),
        (
            "</body>",
            f"<p>{_NORMAL_CHECKBOX}</p></body>",
            "정상/비정상 칸 20개(19개 필요)",
        ),
        (f"다운1: {_MU_CHECKBOX}", "다운1: □유 / ☑ 무", "유/무 칸 3개(4개 필요)"),
        ("</body>", f"<p>{_MU_CHECKBOX}</p></body>", "유/무 칸 5개(4개 필요)"),
    ],
)
def test_unexpected_template_gives_an_error_and_no_ledger(tmp_path, old, new, problem):
    xml = _SECTION0_XML.replace(old, new)
    template = _write_template(tmp_path / "edited.hwpx", xml)
    with pytest.raises(ValueError, match="'edited.hwpx'") as error:
        _generate(tmp_path, template)
    assert f": {problem}. " in str(error.value)
    assert not (tmp_path / "output.hwpx").exists()


def test_finished_ledger_is_not_used_as_the_template(
    tmp_path, template_path, mocker, capsys
):
    output = tmp_path / "reports"
    output.mkdir()
    finished = tmp_path / f"{cfg.HWPX_REPORT_BASE}_202604.hwpx"
    _generate(tmp_path, template_path, output_path=str(finished))
    mocker.patch.object(
        main, "discover_and_run_checkers", return_value=CheckerResult(300000)
    )

    main._run_inspection(str(tmp_path), str(output), "202605")

    console = "".join(capsys.readouterr().out.split())
    assert "HWPX점검대장생성중오류발생" in console
    assert finished.name.replace(" ", "") in console
    assert list(output.glob("*.hwpx")) == []


def test_login_finding_reaches_hwpx_without_marking_download(tmp_path, template_path):
    result = run_pipeline(
        pd.DataFrame({"sample": [1]}),
        [CheckSpec(lambda frame: frame, cfg.LOGIN_REPORT_OFF_HOURS_SUFFIX, "login")],
        cfg.LOGIN_CHECK_REPORT_BASE,
        str(tmp_path),
        "202603",
    )
    xml = _generate(tmp_path, template_path, outcomes=_outcomes() | result.outcomes)
    assert _find_normal_abnormal(xml)[5:8] == [ABNORMAL] * 3
    assert _find_yu_mu(xml) == [MU_NOT_DETECTED] * 4


def test_rerun_isolates_excel_zip_and_hwpx(
    tmp_path, template_path, mocker, monkeypatch
):
    output = tmp_path / "reports"
    monkeypatch.setenv("DOWNLOAD_DIR", str(tmp_path))
    monkeypatch.setenv("SAVE_DIR", str(output))
    mocker.patch.object(main, "get_prev_month_yyyymm", return_value="202603")
    mocker.patch("src.utils.datetime").today.return_value = pd.Timestamp("2026-04-01")
    Path(template_path).rename(tmp_path / f"{cfg.HWPX_REPORT_BASE}.hwpx")
    source = tmp_path / f"{cfg.LOGIN_LOG_FILE_PREFIX}202604.xlsx"
    month = output / "202603"
    report = f"{cfg.HWPX_REPORT_BASE}_202603.hwpx"
    archive = f"{cfg.LOGIN_CHECK_REPORT_BASE}.zip"
    finding = cfg.finding_filename(
        cfg.LOGIN_CHECK_REPORT_BASE, cfg.LOGIN_REPORT_OFF_HOURS_SUFFIX, "202603"
    )

    def run_at(hour):
        pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["example"],
                cfg.COL_IP: ["192.0.2.1"],
                cfg.COL_ACCESS_TIME: [pd.Timestamp(2026, 3, 10, hour)],
            }
        ).to_excel(source, index=False)
        main.main()

    run_at(2)
    assert _find_normal_abnormal(_read_section_xml(month / report))[5] == ABNORMAL
    with zipfile.ZipFile(month / archive) as first:
        assert finding in first.namelist()
    originals = {f: f.read_bytes() for f in month.iterdir()}

    run_at(10)
    (rerun,) = [p for p in month.iterdir() if p.is_dir()]
    assert not (rerun / finding).exists()
    with zipfile.ZipFile(rerun / archive) as second:
        assert second.namelist() == [f"{cfg.LOGIN_CHECK_REPORT_BASE}_202603.xlsx"]
    assert _find_normal_abnormal(_read_section_xml(rerun / report))[5] == NORMAL
    assert all(f.read_bytes() == data for f, data in originals.items())


def test_ledger_shows_the_inspection_date_and_month(tmp_path, template_path, mocker):
    output = tmp_path / "reports"
    output.mkdir()
    Path(template_path).rename(tmp_path / f"{cfg.HWPX_REPORT_BASE}.hwpx")
    mocker.patch("src.utils.datetime").today.return_value = datetime(2026, 11, 5, 9)
    mocker.patch.object(
        main, "discover_and_run_checkers", return_value=CheckerResult(1234567)
    )

    main._run_inspection(str(tmp_path), str(output), "202610")

    xml = _read_section_xml(output / f"{cfg.HWPX_REPORT_BASE}_202610.hwpx")
    assert "<p>점검일: 2026. 11. 5.</p>" in xml
    assert "<p>건수: 1,234,567</p>" in xml
    assert "<p>대상월: (2026년 10월) </p>" in xml


BLANK = "□정상 / □ 비정상"
YU_MU_BLANK = "□ 유 / □ 무"
_ALWAYS_NORMAL = {1, 2, 3, 4, 9, 10, 17}


@pytest.mark.parametrize("source", ["missing", "corrupt", "no_ip_column"])
def test_unperformed_checks_leave_ledger_boxes_blank(tmp_path, template_path, source):
    """A check that could not run must never be reported as 정상 or 무."""
    output = tmp_path / "reports"
    output.mkdir()
    Path(template_path).rename(tmp_path / f"{cfg.HWPX_REPORT_BASE}.hwpx")
    login = tmp_path / f"{cfg.LOGIN_LOG_FILE_PREFIX}{pd.Timestamp.today():%Y%m}.xlsx"
    expected = {i: NORMAL if i in _ALWAYS_NORMAL else BLANK for i in range(19)}
    if source == "corrupt":
        login.write_bytes(b"not a workbook")
    elif source == "no_ip_column":
        pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["example"],
                cfg.COL_ACCESS_TIME: [pd.Timestamp(2026, 3, 10, 2)],
            }
        ).to_excel(login, index=False)
        # The other login checks still ran: off-hours found, holiday clear.
        expected |= {5: ABNORMAL, 6: ABNORMAL, 7: ABNORMAL, 8: NORMAL}

    main._run_inspection(str(tmp_path), str(output), "202603")

    xml = _read_section_xml(output / f"{cfg.HWPX_REPORT_BASE}_202603.hwpx")
    assert dict(enumerate(_find_normal_abnormal(xml))) == expected
    assert _find_yu_mu(xml) == [YU_MU_BLANK] * 4


def test_inspection_keeps_start_date_across_new_year(
    tmp_path, template_path, mocker, monkeypatch, sample_login_df, sample_download_df
):
    output = tmp_path / "reports"
    monkeypatch.setenv("DOWNLOAD_DIR", str(tmp_path))
    monkeypatch.setenv("SAVE_DIR", str(output))
    Path(template_path).rename(tmp_path / f"{cfg.HWPX_REPORT_BASE}.hwpx")
    sample_login_df.to_excel(tmp_path / f"{cfg.LOGIN_LOG_FILE_PREFIX}202612.xlsx")
    prefix = cfg.PERSONAL_INFO_DOWNLOAD_REASON_PREFIX
    sample_download_df.to_excel(tmp_path / f"{prefix}202612.xlsx")
    sample_download_df.head(1).to_excel(tmp_path / f"{prefix}202701.xlsx")

    start = datetime(2026, 12, 31, 23, 59)
    midnight = datetime(2027, 1, 1)
    mocker.patch("src.utils.datetime").today.side_effect = [start] + [midnight] * 6
    main.main()

    ledger = output / "202611" / f"{cfg.HWPX_REPORT_BASE}_202611.hwpx"
    xml = _read_section_xml(ledger)
    assert "<p>건수: 5</p>" in xml
    assert "<p>점검일: 2026. 12. 31.</p>" in xml
