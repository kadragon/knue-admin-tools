import os
from pathlib import Path

import pytest

from utils.date_utils import get_current_and_previous_month
from utils.file_utils import find_target_excel_file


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


def test_newer_file_that_is_not_xls_is_ignored(folders):
    download, work = folders
    _download(download, "a.xls", 1000)
    _download(download, "b.xls.crdownload", 2000)

    assert _processed(download, work) == "a.xls"
