import os
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import Workbook, load_workbook

import app
from main import generate_official_data
from utils.date_utils import get_current_and_previous_month
from utils.file_utils import (
    convert_xls_to_xlsx,
    create_meal_expense_file,
    find_target_excel_file,
    staged_run,
)


@pytest.fixture
def folders(tmp_path):
    for name in ("download", "work"):
        (tmp_path / name).mkdir()
    return tmp_path / "download", tmp_path / "work"


def _download(folder, suffix, modified):
    month, _ = get_current_and_previous_month()
    path = folder / f"초과근무월집계_{month}{suffix}"
    path.write_text(suffix)
    os.utime(path, (modified, modified))


def _processed(download, work):
    return Path(find_target_excel_file("초과근무월집계", str(download), str(work))).read_text()


@pytest.mark.parametrize("newest", ["a.xls", "b.xls", "c.xls"])
def test_newest_download_is_processed(folders, newest):
    download, work = folders
    for suffix in ("a.xls", "b.xls", "c.xls"):
        _download(download, suffix, 2000 if suffix == newest else 1000)

    assert _processed(download, work) == newest


def test_rerun_picks_up_a_newer_download(folders):
    download, work = folders
    _download(download, "a.xls", 1000)
    assert _processed(download, work) == "a.xls"

    _download(download, "b.xls", 2000)
    assert _processed(download, work) == "b.xls"


def test_rerun_replaces_a_read_only_copy(folders):
    download, work = folders
    _download(download, "a.xls", 1000)
    copy = find_target_excel_file("초과근무월집계", str(download), str(work))
    os.chmod(copy, 0o400)

    _download(download, "b.xls", 2000)
    assert _processed(download, work) == "b.xls"


def test_rerun_keeps_the_mode_of_a_writable_copy(folders):
    download, work = folders
    _download(download, "a.xls", 1000)
    copy = find_target_excel_file("초과근무월집계", str(download), str(work))
    os.chmod(copy, 0o660)
    before = os.stat(copy).st_mode

    find_target_excel_file("초과근무월집계", str(download), str(work))
    assert os.stat(copy).st_mode == before


def test_newer_download_from_another_month_is_ignored(folders):
    download, work = folders
    _download(download, "current.xls", 1000)
    _, previous = get_current_and_previous_month()
    older_month = download / f"초과근무월집계_{previous}.xls"
    older_month.write_text("previous")
    os.utime(older_month, (2000, 2000))

    assert _processed(download, work) == "current.xls"


def test_newer_file_that_is_not_xls_is_ignored(folders):
    download, work = folders
    _download(download, "a.xls", 1000)
    _download(download, "b.xls.crdownload", 2000)

    assert _processed(download, work) == "a.xls"


@pytest.mark.parametrize(
    ("file_type", "downloaded", "copied"),
    [
        ("초과근무승인", "초과근무승인(서무용)_", "초과근무내역("),
        ("초과근무월집계", "초과근무월집계_", "초과근무월집계("),
    ],
)
def test_copy_is_named_after_the_previous_month(folders, file_type, downloaded, copied):
    download, work = folders
    month, previous = get_current_and_previous_month()
    (download / f"{downloaded}{month}01.xls").write_text("new")

    copy = find_target_excel_file(file_type, str(download), str(work))

    assert Path(copy) == work / previous / f"{copied}{previous}).xls"


def test_missing_download_is_named_in_the_error(folders):
    download, work = folders

    with pytest.raises(FileNotFoundError, match="No 초과근무승인 file found"):
        find_target_excel_file("초과근무승인", str(download), str(work))


@pytest.mark.parametrize("blank", [app.DOWNLOAD_DIR_KEY, app.WORK_DIR_KEY])
def test_both_folders_are_required(folders, capsys, blank):
    download, work = folders
    inputs = {app.DOWNLOAD_DIR_KEY: str(download), app.WORK_DIR_KEY: str(work)}

    assert app.validate_inputs(inputs)
    assert not app.validate_inputs(inputs | {blank: ""})
    assert "필수 입력값" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("key", "label"),
    [(app.DOWNLOAD_DIR_KEY, "다운로드 폴더"), (app.WORK_DIR_KEY, "작업 폴더")],
)
def test_file_in_folder_prompt_stops_before_save(folders, monkeypatch, capsys, key, label):
    download, work = folders
    file = download / "export.xls"
    file.touch()
    inputs = {
        app.DOWNLOAD_DIR_KEY: str(download),
        app.WORK_DIR_KEY: str(work),
        app.OFFICIAL_DATA_NAMES_STR_KEY: "",
    }
    inputs[key] = str(file)
    monkeypatch.setattr(app, "load_config", lambda: inputs)
    monkeypatch.setattr(app.Prompt, "ask", lambda _, default: default)
    monkeypatch.setattr(app.Confirm, "ask", lambda *args, **kwargs: True)
    monkeypatch.setattr(app, "save_config", lambda _: pytest.fail("saved invalid settings"))
    monkeypatch.setattr(app, "run_processing", lambda _: pytest.fail("started processing"))

    with pytest.raises(SystemExit) as error:
        app.main()

    assert error.value.code == 1
    out = capsys.readouterr().out
    assert f"{label} 경로가 파일" in out
    assert file.name not in out


def test_missing_work_folder_is_created(folders):
    download, work = folders
    target = work / "new" / "results"
    inputs = {app.DOWNLOAD_DIR_KEY: str(download), app.WORK_DIR_KEY: str(target)}
    assert app.validate_inputs(inputs)
    assert target.is_dir()


def _convert_fixture(source, monkeypatch):
    # Exercise pandas inference with the installed XLSX writer instead of adding an XLS writer.
    read_excel = pd.read_excel

    def read_fixture(path, engine, **kwargs):
        return read_excel(source, engine="openpyxl", **kwargs)

    monkeypatch.setattr(pd, "read_excel", read_fixture)
    return convert_xls_to_xlsx(str(source.with_name("copy.xls")))


def test_monthly_decimal_text_keeps_official_totals(tmp_path, monkeypatch, capsys):
    source = tmp_path / "monthly.xlsx"
    book = Workbook()
    book.active.append(["성명", "초과근무인정시간", "출근근무일수"])
    book.active.append([None] * 3)
    book.active.append(["A", "34.0", "20.0"])
    book.active.append(["B", "24.0", "19.5"])
    book.active.append(["C", "0034", "020"])
    book.active.append(["D", "0034 : 01", "N/A"])
    book.save(source)

    converted = _convert_fixture(source, monkeypatch)
    rows = list(load_workbook(converted).active.values)
    assert rows[-2:] == [("C", "0034", "020"), ("D", "0034 : 01", "N/A")]
    generate_official_data(converted, {}, ["A", "B", "C"])

    lines = capsys.readouterr().out.splitlines()
    assert "A | 34 | 20 |  0" in lines
    assert "B | 24 | 19 |  0" in lines
    assert "C | 34 | 20 |  0" in lines


def test_conversion_preserves_cell_types(tmp_path, monkeypatch):
    source = tmp_path / "source.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.append(["ID", "Note", "Text", "Code", "Count", "Date"])
    day = datetime(2026, 11, 1)
    sheet.append(["001", "N/A", "=1+1", "#REF!", 7, day])
    sheet["C2"].data_type = sheet["D2"].data_type = "s"
    book.save(source)
    converted = _convert_fixture(source, monkeypatch)

    row = load_workbook(converted).active[2]
    assert [cell.value for cell in row] == ["001", "N/A", "=1+1", "#REF!", 7, day]
    assert [cell.data_type for cell in row] == ["s", "s", "s", "s", "n", "d"]


@pytest.mark.parametrize("folder", ["work.xls", "초과근무내역(보관)"])
def test_output_directory_is_preserved(tmp_path, monkeypatch, folder):
    parent = tmp_path / folder
    parent.mkdir()
    source = parent / "초과근무내역(202611).xls"
    monkeypatch.setattr(pd, "read_excel", lambda *a, **kw: pd.DataFrame({"ID": [1]}))

    converted = convert_xls_to_xlsx(str(source))
    assert Path(converted) == source.with_suffix(".xlsx")
    review = parent / "매식비(202611).xlsx"
    with create_meal_expense_file(converted) as temporary:
        assert Path(temporary).read_bytes() == Path(converted).read_bytes()
        assert not review.exists()
    assert review.read_bytes() == Path(converted).read_bytes()


def test_interrupted_copy_keeps_previous_download(folders, monkeypatch):
    download, work = folders
    _download(download, "a.xls", 1000)
    copy = Path(find_target_excel_file("초과근무월집계", str(download), str(work)))

    def fail_copy(source, destination):
        Path(destination).write_bytes(b"partial")
        raise OSError("disk full")

    monkeypatch.setattr("shutil.copyfile", fail_copy)
    with pytest.raises(OSError, match="disk full"):
        find_target_excel_file("초과근무월집계", str(download), str(work))

    assert copy.read_text() == "a.xls"
    assert list(copy.parent.iterdir()) == [copy]


def test_failed_conversion_keeps_previous_workbook(tmp_path, monkeypatch):
    converted = tmp_path / "copy.xlsx"
    converted.write_bytes(b"previous workbook")
    monkeypatch.setattr(pd, "read_excel", lambda *a, **kw: pd.DataFrame({"ID": [1]}))

    def fail_write(frame, writer, **kwargs):
        writer.book.create_sheet()
        raise OSError("disk full")

    monkeypatch.setattr(pd.DataFrame, "to_excel", fail_write)
    with pytest.raises(OSError, match="disk full"):
        convert_xls_to_xlsx(str(tmp_path / "copy.xls"))

    assert converted.read_bytes() == b"previous workbook"
    assert list(tmp_path.iterdir()) == [converted]


def test_run_uses_one_month_across_midnight(folders, monkeypatch, capsys):
    from datetime import date, timedelta
    from unittest.mock import patch

    from main import main

    download, work = folders
    (download / "초과근무승인(서무용)_202612.xls").touch()
    (download / "초과근무월집계_202612.xls").touch()
    (download / "초과근무월집계_202701.xls").touch()

    def read_export(path, **kwargs):
        if "초과근무내역" in Path(path).name:
            return pd.DataFrame({"성명": ["A"], "일자": [datetime(2026, 11, 1)], "매식비": [""]})
        hours = 34 if Path(path).parent.name == "202611" else 12
        return pd.DataFrame({"성명": ["", "A"], "초과근무인정시간": ["", hours], "출근근무일수": ["", 20]})

    monkeypatch.setattr(pd, "read_excel", read_export)
    with patch("utils.date_utils.datetime") as clock:
        clock.timedelta = timedelta
        clock.date.today.side_effect = [date(2026, 12, 31), date(2027, 1, 1)]
        main(str(download), str(work), "B, A")

    out = capsys.readouterr().out
    assert "B | ⚠️ 월집계에 이 성명의 행이 없습니다" in out
    assert "A | 34 | 20 |  1" in out
    assert not (work / "202612").exists()


def test_newer_directory_named_like_a_download_is_ignored(folders):
    download, work = folders
    _download(download, "a.xls", 1000)
    month, _ = get_current_and_previous_month()
    (download / f"초과근무월집계_{month}b.xls").mkdir()

    assert _processed(download, work) == "a.xls"


def test_bracketed_folder_names_survive_confirmation_and_completion(monkeypatch, capsys):
    inputs = {
        app.DOWNLOAD_DIR_KEY: "[new]downloads",
        app.WORK_DIR_KEY: "[archive]results",
        app.OFFICIAL_DATA_NAMES_STR_KEY: "",
    }
    monkeypatch.setattr(app, "cli_main", lambda **kwargs: "[archive]results/202611/run-002")

    app.show_config_summary(inputs)
    app.run_processing(inputs)

    out = capsys.readouterr().out
    assert "[new]downloads" in out
    assert out.count("[archive]results") == 2
    assert "[archive]results/202611/run-002" in out


@pytest.mark.parametrize("damaged", ["approval", "monthly"])
def test_damaged_retry_preserves_the_entire_previous_run(folders, monkeypatch, capsys, damaged):
    download, work = folders
    # Keep the full path on one line regardless of pytest's temporary root.
    monkeypatch.setattr(app, "console", app.Console(width=len(str(work)) + 80))
    current, previous = get_current_and_previous_month()
    sources = {
        "approval": download / f"초과근무승인(서무용)_{current}.xls",
        "monthly": download / f"초과근무월집계_{current}.xls",
    }
    inputs = {
        app.DOWNLOAD_DIR_KEY: str(download),
        app.WORK_DIR_KEY: str(work),
        app.OFFICIAL_DATA_NAMES_STR_KEY: "A",
    }
    read_excel = pd.read_excel

    def read_export(path, **kwargs):
        data = Path(path).read_bytes()
        if data == b"damaged":
            return read_excel(path, **kwargs)
        if data.startswith(b"approval"):
            return pd.DataFrame({"성명": ["A"], "일자": [datetime(2026, 11, 1)], "매식비": [""]})
        return pd.DataFrame({"성명": ["", "A"], "초과근무인정시간": ["", 34], "출근근무일수": ["", 20]})

    monkeypatch.setattr(pd, "read_excel", read_export)
    for key, path in sources.items():
        path.write_text(key)
    app.run_processing(inputs)
    capsys.readouterr()
    month = work / previous
    original = {p: p.read_bytes() for p in month.iterdir()}
    assert len(original) == 5

    for key, path in sources.items():
        path.write_text(key + "-new")
    sources[damaged].write_bytes(b"damaged")
    with pytest.raises(ValueError, match="엑셀 파일을 읽지 못했습니다"):
        app.run_processing(inputs)

    out = capsys.readouterr().out
    assert "결과 폴더" not in out
    assert list(work.iterdir()) == [month]
    assert {p: p.read_bytes() for p in month.iterdir()} == original
    assert "이번 실행의 결과를 저장하지 않았습니다" in out

    sources[damaged].write_text(damaged + "-new")
    app.run_processing(inputs)
    retry = month / "run-002"
    assert str(retry) in capsys.readouterr().out
    assert {p.name for p in retry.iterdir()} == {p.name for p in original}
    assert {p.read_text() for p in retry.glob("*.xls")} == {"approval-new", "monthly-new"}
    assert all(p.read_bytes() == data for p, data in original.items())


def test_published_run_inherits_folder_defaults_and_survives_cleanup_error(tmp_path, monkeypatch):
    mkdir = os.mkdir
    modes = {}

    def record_mode(path, mode=0o777, **kwargs):
        modes[Path(path)] = mode
        return mkdir(path, mode, **kwargs)

    def deny_empty_cleanup(path):
        raise PermissionError("busy")

    monkeypatch.setattr(os, "mkdir", record_mode)
    monkeypatch.setattr(Path, "rmdir", deny_empty_cleanup)
    with staged_run(str(tmp_path), "202611") as (staging, destination):
        month = Path(staging) / "202611"
        month.mkdir()
        (month / "report.xlsx").write_bytes(b"complete")

    assert modes[Path(staging)] == modes[month] == 0o777
    assert list(Path(staging).iterdir()) == []
    assert (Path(destination) / "report.xlsx").read_bytes() == b"complete"
