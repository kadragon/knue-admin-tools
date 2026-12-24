import pytest
from openpyxl import Workbook

import app
from main import generate_official_data, process_overtime_approval
from utils.file_utils import convert_xls_to_xlsx

HEADERS = ["성명", "초과근무인정시간", "출근근무일수"]


def _monthly_file(tmp_path, headers):
    path = tmp_path / "초과근무월집계(202611).xlsx"
    book = Workbook()
    book.active.append(headers)
    book.active.append([None] * len(headers))
    book.active.append(["A", "0034 : 01", 20])
    book.save(path)
    return str(path)


@pytest.mark.parametrize("missing", HEADERS)
def test_missing_header_stops_the_run(tmp_path, capsys, missing):
    headers = ["기타" if header == missing else header for header in HEADERS]

    with pytest.raises(ValueError, match=f"'{missing}'"):
        generate_official_data(_monthly_file(tmp_path, headers), {"A": 2}, ["A"])

    assert "완료" not in capsys.readouterr().out


def test_official_data_table(tmp_path, capsys):
    generate_official_data(_monthly_file(tmp_path, HEADERS), {"A": 2}, ["A"])

    out = capsys.readouterr().out
    assert "A | 34 | 20 |  2" in out
    assert "✓ 공문 데이터 생성 완료" in out


def test_unparsable_monthly_values_warn_without_the_name(tmp_path, caplog):
    path = tmp_path / "초과근무월집계(202611).xlsx"
    book = Workbook()
    for row in (HEADERS, [None] * 3, ["가나다", "bad", "bad"]):
        book.active.append(row)
    book.save(path)

    generate_official_data(str(path), {}, [])

    assert [record.levelname for record in caplog.records] == ["WARNING"] * 2
    assert caplog.text.count("행 3") == 2
    assert "가나다" not in caplog.text


def test_invalid_approval_rows_warn_without_name_or_file(tmp_path, caplog):
    path = tmp_path / "초과근무내역(202611).xlsx"
    book = Workbook()
    book.active.append(["ID", "매식비", None, None, None, "성명", None, "일자"])
    book.active.append([1, None, None, None, None, 987, None, "가나다"])
    book.save(path)

    process_overtime_approval(str(path))

    assert caplog.text.count("행 2") == 2
    for value in ("가나다", "987", "매식비(202611)"):
        assert value not in caplog.text


def test_file_error_panel_omits_the_file_name(monkeypatch, capsys):
    def fail(**_):
        raise PermissionError(13, "Permission denied", "/tmp/가나다.xls")

    monkeypatch.setattr(app, "cli_main", fail)

    with pytest.raises(PermissionError):
        app.run_processing(
            {
                app.DOWNLOAD_DIR_KEY: "",
                app.WORK_DIR_KEY: "",
                app.MEAL_FEE_KEY: "",
                app.OFFICIAL_DATA_NAMES_STR_KEY: "",
            }
        )

    out = capsys.readouterr().out
    assert "Permission denied" in out
    assert "가나다" not in out


def test_unreadable_workbook_error_omits_its_content(tmp_path):
    # xlrd quotes the first bytes of a file that is not a workbook.
    path = tmp_path / "초과근무내역(202611).xls"
    path.write_text("John Doe, 1001")

    with pytest.raises(ValueError, match="엑셀 파일을 읽지 못했습니다") as error:
        convert_xls_to_xlsx(str(path))

    assert "John" not in app.error_text(error.value)


def test_shared_name_is_reported_instead_of_mixed(tmp_path, capsys):
    path = tmp_path / "초과근무월집계(202611).xlsx"
    book = Workbook()
    for row in (HEADERS, [None] * 3, ["A", 30, 20], ["B", 12, 18], ["A", 5, 10]):
        book.active.append(row)
    book.save(path)

    generate_official_data(str(path), {"A": 7, "B": 3}, ["A", "B"])

    lines = capsys.readouterr().out.splitlines()
    (shared,) = [line for line in lines if line.startswith("A | ")]
    assert "성명이 같은 행이 2개" in shared
    assert "B | 12 | 18 |  3" in lines


def test_name_without_a_monthly_row_gets_a_notice(tmp_path, capsys):
    generate_official_data(_monthly_file(tmp_path, HEADERS), {"B": 2}, ["A", "B"])

    lines = capsys.readouterr().out.splitlines()
    (unknown,) = [line for line in lines if line.startswith("B | ")]
    assert "월집계에 이 성명의 행이 없습니다" in unknown
    assert "A | 34 | 20 |  0" in lines


def test_unreadable_monthly_value_gets_a_notice(tmp_path, capsys):
    path = tmp_path / "초과근무월집계(202611).xlsx"
    book = Workbook()
    for row in (
        HEADERS,
        [None] * 3,
        ["A", "bad", 20],
        ["B", 12, "bad"],
        ["C", "bad", "bad"],
        ["D", None, None],
    ):
        book.active.append(row)
    book.save(path)

    generate_official_data(str(path), {"A": 7}, ["A", "B", "C", "D"])

    lines = capsys.readouterr().out.splitlines()
    notices = {line[0]: line for line in lines if "읽을 수 없습니다" in line}
    assert set(notices) == {"A", "B", "C"}
    assert "월집계의 초과근무인정시간 값을" in notices["A"]
    assert "월집계의 출근근무일수 값을" in notices["B"]
    assert "월집계의 초과근무인정시간, 출근근무일수 값을" in notices["C"]
    assert "D |  0 |  0 |  0" in lines
