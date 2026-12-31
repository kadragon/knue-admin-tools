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


@pytest.mark.parametrize("compact", [False, True])
def test_counts_follow_approval_headers(tmp_path, caplog, compact):
    source = tmp_path / "초과근무내역(202611).xlsx"
    book = Workbook()
    headers = ["성명", "일자", "매식비"]
    row = ["A", datetime(2026, 11, 1), None]
    if not compact:
        headers += ["ID", "기타", "부서", "코드", "구분"]
        row += [1, None, "B", None, "C"]
    book.active.append(headers)
    book.active.append(["B", datetime(2026, 11, 1), "X"])
    book.active.append(row)
    book.save(source)

    assert process_overtime_approval(str(source)) == {"A": 1}
    assert not caplog.records


def test_failed_review_never_publishes_unfiltered_rows(tmp_path, monkeypatch):
    source = tmp_path / "초과근무내역(202611).xlsx"
    review = tmp_path / "매식비(202611).xlsx"
    book = Workbook()
    book.active.append(["성명", "매식비", "일자"])
    book.active.append(["A", "X", datetime(2026, 11, 1)])
    book.save(source)
    review.write_bytes(b"previous review")

    def fail_save(self, path):
        raise OSError("disk full")

    monkeypatch.setattr(Workbook, "save", fail_save)
    with pytest.raises(OSError, match="disk full"):
        process_overtime_approval(str(source))

    assert review.read_bytes() == b"previous review"
    assert set(tmp_path.iterdir()) == {source, review}


@pytest.mark.parametrize("linked_review", [False, True])
def test_review_cannot_overwrite_approval_source(tmp_path, linked_review):
    from shutil import SameFileError

    source = tmp_path / ("초과근무내역(202611).xlsx" if linked_review else "approval.xlsx")
    book = Workbook()
    book.active.append(["ID", "매식비", None, None, None, "성명", None, "일자"])
    book.active.append([1, "X", None, None, None, "A", None, datetime(2026, 11, 1)])
    book.save(source)
    original = source.read_bytes()
    if linked_review:
        (tmp_path / "매식비(202611).xlsx").symlink_to(source.name)

    with pytest.raises(SameFileError):
        process_overtime_approval(str(source))

    assert source.read_bytes() == original
