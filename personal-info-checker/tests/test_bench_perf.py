"""Synthetic checks for the KORUS performance benchmark."""

from src import utils
from tools import bench_perf


def test_current_write_times_the_report_writer(tmp_path, mocker, sample_login_df):
    writer = mocker.spy(utils, "save_excel_with_autofit")
    mocker.patch.object(bench_perf, "_write_xlsxwriter_styled")
    timings = {}

    bench_perf.bench_write(sample_login_df, str(tmp_path), timings)

    writer.assert_called_once_with(sample_login_df, str(tmp_path / "write_probe.xlsx"))
    assert "CURRENT write total" in timings
