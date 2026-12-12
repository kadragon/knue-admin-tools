from datetime import datetime

import pytest
from openpyxl import Workbook, load_workbook

from main import process_overtime_approval


@pytest.mark.parametrize("header", ["매식비", "기타"])
def test_review_and_counts(tmp_path, capsys, header):
    source = tmp_path / "초과근무내역(202611).xlsx"
    book = Workbook()
    sheet = book.active
    sheet.append(["ID", header, None, None, None, "성명", None, "일자"])
    rows = [(1, "A", None), (2, "A", "X"), (3, "B", "X"), (4, "A", "x")]
    for number, name, flag in rows:
        sheet.append([number, flag, None, None, None, name, None, datetime(2026, 11, number)])
    book.save(source)
    original = source.read_bytes()

    counts = process_overtime_approval(str(source))

    assert source.read_bytes() == original
    review = load_workbook(tmp_path / "매식비(202611).xlsx")
    ids = [row[0] for row in review.active.iter_rows(min_row=2, values_only=True)]
    messages = capsys.readouterr().out.splitlines()
    if header == "매식비":
        assert ids == [1, 4]
        assert counts == {"A": 2}
    else:
        assert ids == [1, 2, 3, 4]
        assert counts == {"A": 3, "B": 1}
        assert messages.pop(1) == "❌ '매식비'라는 헤더가 없습니다."
    assert messages == [
        "✓ 초과근무 검토 완료",
        "✓ 초과근무 조교 / 사전보고 등 검토 완료",
        "✓ 초과근무 월집계 파일 생성 완료",
    ]
