"""Synthetic checks for the KORUS performance benchmark."""

import sys

from src import utils
from tools import bench_perf


def test_current_write_times_the_report_writer(tmp_path, mocker, sample_login_df):
    writer = mocker.spy(utils, "save_excel_with_autofit")
    mocker.patch.object(bench_perf, "_write_xlsxwriter_styled")
    timings = {}

    bench_perf.bench_write(sample_login_df, str(tmp_path), timings)

    writer.assert_called_once_with(sample_login_df, str(tmp_path / "write_probe.xlsx"))
    assert "CURRENT write total" in timings


def test_benchmark_reaches_filters_without_xlsxwriter(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "xlsxwriter", None)
    monkeypatch.setattr(sys, "argv", ["bench_perf.py", "--rows", "20", "--users", "3"])

    bench_perf.main()

    output = capsys.readouterr().out
    assert "xlsxwriter" in output and "skipped" in output
    assert "download _enrich_access_log" in output
    assert "=== SUMMARY" in output
