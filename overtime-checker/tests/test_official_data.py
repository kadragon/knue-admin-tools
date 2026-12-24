import pytest
from openpyxl import Workbook

from main import generate_official_data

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
