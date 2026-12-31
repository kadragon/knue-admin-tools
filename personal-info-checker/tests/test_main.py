"""
Tests for main module.

GENERATED FROM SPEC-test-coverage-improvement-1
Trace: SPEC-test-coverage-improvement-1, TEST-main-1
"""

import os
import pkgutil
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest

from src import checkers, main
from src import config as cfg
from src.results import CheckerResult


class TestDiscoverAndRunCheckers:
    def test_discover_and_run_checkers_with_checkers(self, mocker):
        # Mock pkgutil to return a fake module
        mock_module_info = mocker.MagicMock()
        mock_module_info.name = "test_checker"
        mocker.patch("pkgutil.iter_modules", return_value=[mock_module_info])

        # Mock importlib
        mock_module = mocker.MagicMock()
        mock_func = mocker.MagicMock(return_value=CheckerResult(10))
        mock_module.__dict__ = {"run_check": mock_func}
        mocker.patch("importlib.import_module", return_value=mock_module)

        # Mock getattr
        mocker.patch.object(main, "getattr", return_value=mock_func, create=True)

        result = main.discover_and_run_checkers("download_dir", "save_dir", "202309")
        assert result.record_count == 10

    def test_attachment5_excluded_from_total(self, mocker):
        finding = ("attachment5", "check")
        results = {
            "login_checker": CheckerResult(2),
            "personal_file_checker": CheckerResult(3),
            "download_reason_checker": CheckerResult(4),
            "ncmarm001_checker": CheckerResult(5, {finding: True}, ["skipped check"]),
        }
        for name, result in results.items():
            mocker.patch(f"src.checkers.{name}.run_check", return_value=result)

        total = main.discover_and_run_checkers("d", "s", "202309")

        assert total == CheckerResult(9, {finding: True}, ["skipped check"])

    def test_discover_and_run_checkers_no_checkers(self, mocker):
        mocker.patch("pkgutil.iter_modules", return_value=[])

        result = main.discover_and_run_checkers("download_dir", "save_dir", "202309")
        assert result == CheckerResult()

    def test_discover_and_run_checkers_invalid_module(self, mocker):
        mock_module_info = mocker.MagicMock()
        mock_module_info.name = "invalid"
        mocker.patch("pkgutil.iter_modules", return_value=[mock_module_info])

        mocker.patch("importlib.import_module", side_effect=Exception("Import error"))
        mocker.patch.object(main, "print_error")

        result = main.discover_and_run_checkers("download_dir", "save_dir", "202309")
        assert result == CheckerResult()

    def test_discover_and_run_checkers_no_run_check(self, mocker):
        mock_module_info = mocker.MagicMock()
        mock_module_info.name = "test_checker"
        mocker.patch("pkgutil.iter_modules", return_value=[mock_module_info])

        mock_module = mocker.MagicMock()
        mocker.patch("importlib.import_module", return_value=mock_module)
        mocker.patch.object(main, "getattr", return_value=None, create=True)
        mocker.patch.object(main, "print_error")

        result = main.discover_and_run_checkers("download_dir", "save_dir", "202309")
        assert result.record_count == 0
        assert len(result.not_run) == 1

    def test_discover_and_run_checkers_none_return(self, mocker):
        mock_module_info = mocker.MagicMock()
        mock_module_info.name = "test_checker"
        mocker.patch("pkgutil.iter_modules", return_value=[mock_module_info])

        mock_module = mocker.MagicMock()
        mock_func = mocker.MagicMock(return_value=None)
        mock_module.__dict__ = {"run_check": mock_func}
        mocker.patch("importlib.import_module", return_value=mock_module)
        mocker.patch.object(main, "getattr", return_value=mock_func, create=True)

        result = main.discover_and_run_checkers("download_dir", "save_dir", "202309")
        assert result.record_count == 0
        assert len(result.not_run) == 1

    def test_discover_and_run_checkers_exception_during_execution(self, mocker, capsys):
        """Test exception handling during checker execution (lines 69-70)."""
        mock_module_info = mocker.MagicMock()
        mock_module_info.name = "failing_checker"
        mocker.patch("pkgutil.iter_modules", return_value=[mock_module_info])

        # Mock import to raise exception during execution
        mocker.patch(
            "importlib.import_module",
            side_effect=Exception("Unexpected error during check"),
        )

        result = main.discover_and_run_checkers("download_dir", "save_dir", "202309")

        # Should handle exception and return 0
        assert result.record_count == 0
        assert len(result.not_run) == 1

        # Verify error message was output (check captured output)
        captured = capsys.readouterr()
        assert "예상치 못한 오류" in captured.out or "예상치 못한 오류" in str(captured)

    def test_checker_order_respected(self, mocker):
        """Checkers in CHECKER_ORDER run in that order regardless of discovery order."""
        call_order = []

        def make_mock_info(name):
            m = mocker.MagicMock()
            m.name = name
            return m

        # iter_modules returns them in reverse CHECKER_ORDER to make the test meaningful
        mocker.patch(
            "pkgutil.iter_modules",
            return_value=[
                make_mock_info("download_reason_checker"),
                make_mock_info("personal_file_checker"),
                make_mock_info("login_checker"),
            ],
        )

        def make_module(name):
            mod = mocker.MagicMock()

            def run_check(*_):
                call_order.append(name)
                return CheckerResult(1)

            mod.run_check = run_check
            return mod

        modules = {
            ".download_reason_checker": make_module("download_reason_checker"),
            ".personal_file_checker": make_module("personal_file_checker"),
            ".login_checker": make_module("login_checker"),
        }

        def import_side_effect(name, **_):
            return modules[name]

        mocker.patch("importlib.import_module", side_effect=import_side_effect)

        main.discover_and_run_checkers("d", "s", "202309")

        assert call_order == [
            "login_checker",
            "personal_file_checker",
            "download_reason_checker",
        ]

    def test_unknown_checker_runs_after_ordered_ones(self, mocker):
        """A checker not in CHECKER_ORDER runs after the known ones, alphabetically."""
        call_order = []

        def make_mock_info(name):
            m = mocker.MagicMock()
            m.name = name
            return m

        mocker.patch(
            "pkgutil.iter_modules",
            return_value=[
                make_mock_info("zzz_checker"),
                make_mock_info("login_checker"),
            ],
        )

        def make_module(name):
            mod = mocker.MagicMock()

            def run_check(*_):
                call_order.append(name)
                return CheckerResult(1)

            mod.run_check = run_check
            return mod

        modules = {
            ".zzz_checker": make_module("zzz_checker"),
            ".login_checker": make_module("login_checker"),
        }

        def import_side_effect(name, **_):
            return modules[name]

        mocker.patch("importlib.import_module", side_effect=import_side_effect)

        main.discover_and_run_checkers("d", "s", "202309")

        assert call_order[0] == "login_checker"
        assert call_order[1] == "zzz_checker"


class TestCheckerOrderConsistency:
    """Guards that CHECKER_ORDER contains only real, discoverable checker modules."""

    def test_checker_order_entries_exist_as_modules(self):
        """Every name in CHECKER_ORDER must match a discovered *_checker module.

        This prevents silent drift when checkers are added or removed —
        an obsolete name in CHECKER_ORDER would never run and would not be obvious.
        """
        discovered = {
            info.name
            for info in pkgutil.iter_modules(checkers.__path__)
            if info.name.endswith("_checker")
        }
        for name in main.CHECKER_ORDER:
            assert name in discovered, (
                f"CHECKER_ORDER entry '{name}' does not correspond to any "
                f"discovered checker module. Remove it from CHECKER_ORDER or "
                f"add the missing checker file."
            )


class TestMain:
    """Tests for main() function."""

    def test_main_missing_save_dir(self, mocker, monkeypatch):
        """Test main() when SAVE_DIR environment variable is not set (lines 83-88)."""
        monkeypatch.delenv("SAVE_DIR", raising=False)
        monkeypatch.setenv("DOWNLOAD_DIR", "/some/path")
        mock_print_error = mocker.patch("src.main.print_error")

        assert main.main() == 1

        # Verify error was printed
        mock_print_error.assert_called_once()
        call_args = mock_print_error.call_args[0][0]
        assert "SAVE_DIR" in call_args
        assert "환경 변수가 설정되지 않았습니다" in call_args

    def test_main_missing_download_dir(self, mocker, monkeypatch):
        """Test main() when DOWNLOAD_DIR env var is not set (lines 89-94)."""
        monkeypatch.setenv("SAVE_DIR", "/some/path")
        monkeypatch.delenv("DOWNLOAD_DIR", raising=False)
        mock_print_error = mocker.patch("src.main.print_error")

        assert main.main() == 1

        # Verify error was printed
        mock_print_error.assert_called_once()
        call_args = mock_print_error.call_args[0][0]
        assert "DOWNLOAD_DIR" in call_args
        assert "환경 변수가 설정되지 않았습니다" in call_args

    def test_main_zip_error_handling(self, mocker, monkeypatch, tmp_path):
        """Test main() handles zip errors gracefully (lines 108-111)."""
        # Setup temporary directories
        download_dir = tmp_path / "download"
        save_dir = tmp_path / "save"
        download_dir.mkdir()
        save_dir.mkdir()

        monkeypatch.setenv("SAVE_DIR", str(save_dir))
        monkeypatch.setenv("DOWNLOAD_DIR", str(download_dir))

        # Mock functions
        mocker.patch("src.main.get_prev_month_yyyymm", return_value="202311")
        mocker.patch("src.main.make_save_dir", return_value=str(save_dir))
        mocker.patch("src.main.print_header")
        mocker.patch("src.main.print_info")
        mocker.patch(
            "src.main.discover_and_run_checkers",
            return_value=CheckerResult(100),
        )
        mocker.patch("src.main.print_zip_header")

        # Make zip_files_by_prefix raise an exception
        mocker.patch(
            "src.main.zip_files_by_prefix", side_effect=Exception("Zip creation failed")
        )
        mock_print_error = mocker.patch("src.main.print_error")
        mocker.patch("src.main.print_summary")

        assert main.main() == 1

        # Verify error was printed
        mock_print_error.assert_called_once()
        call_args = mock_print_error.call_args[0][0]
        assert "압축 작업 중 오류" in call_args


def _run_with_env_file(root, code, **variables):
    """Run code on a copy of the package beside its own .env file."""
    shutil.copytree(Path(main.__file__).parent, root / "src")
    (root / ".env").write_text(
        f"DOWNLOAD_DIR={root / 'from-file'}\nSAVE_DIR={root / 'reports'}\n",
        encoding="utf-8",
    )
    settings = ("DOWNLOAD_DIR", "SAVE_DIR", "NCMARM001_AUTHORIZED_IDS")
    env = {k: v for k, v in os.environ.items() if k not in settings}
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=root,
        env=env | {"COLUMNS": "1000", "PYTHONIOENCODING": "utf-8"} | variables,
        capture_output=True,
        encoding="utf-8",
        check=True,
    ).stdout


@pytest.mark.parametrize("variables", [{}, {"DOWNLOAD_DIR": "from-environment"}])
def test_env_file_fills_in_what_the_environment_lacks(tmp_path, variables):
    out = _run_with_env_file(tmp_path, "from src.main import main; main()", **variables)

    download_dir = variables.get("DOWNLOAD_DIR", tmp_path / "from-file")
    assert f"원본 데이터 경로: {download_dir}\n" in out
    assert f"결과 저장 경로: {tmp_path / 'reports'}" in out


def test_import_does_not_read_the_env_file(tmp_path):
    code = "import os, src.main; print(os.getenv('SAVE_DIR'))"

    assert _run_with_env_file(tmp_path, code) == "None\n"


class TestHwpxIntegration:
    """Tests for HWPX report generation integration in _run_inspection."""

    def test_generates_hwpx_when_template_exists(self, mocker, tmp_path):
        """_run_inspection calls generate_hwpx_report when template found."""
        download_dir = str(tmp_path / "download")
        save_dir = str(tmp_path / "save")
        os.makedirs(download_dir)
        os.makedirs(save_dir)

        # Create a fake HWPX template in download_dir
        template_name = f"{cfg.HWPX_REPORT_BASE}_202603.hwpx"
        template_path = os.path.join(download_dir, template_name)
        Path(template_path).touch()

        mocker.patch("src.main.print_header")
        mocker.patch("src.main.print_info")
        mocker.patch(
            "src.main.discover_and_run_checkers",
            return_value=CheckerResult(181273),
        )
        mocker.patch("src.main.print_zip_header")
        mocker.patch("src.main.zip_files_by_prefix")
        mocker.patch("src.main.print_summary")
        mock_generate = mocker.patch("src.main.generate_hwpx_report")

        main._run_inspection(download_dir, save_dir, "202603")

        mock_generate.assert_called_once()
        call_kwargs = mock_generate.call_args
        assert call_kwargs[1]["log_count"] == 181273 or call_kwargs[0][3] == 181273

    def test_skips_hwpx_when_no_template(self, mocker, tmp_path):
        """_run_inspection skips HWPX generation when no template found."""
        download_dir = str(tmp_path / "download")
        save_dir = str(tmp_path / "save")
        os.makedirs(download_dir)
        os.makedirs(save_dir)

        mocker.patch("src.main.print_header")
        mocker.patch("src.main.print_info")
        mocker.patch(
            "src.main.discover_and_run_checkers",
            return_value=CheckerResult(100),
        )
        mocker.patch("src.main.print_zip_header")
        mocker.patch("src.main.zip_files_by_prefix")
        mocker.patch("src.main.print_summary")
        mock_generate = mocker.patch("src.main.generate_hwpx_report")

        main._run_inspection(download_dir, save_dir, "202603")

        mock_generate.assert_not_called()

    def test_hwpx_output_path_and_month(self, mocker, tmp_path):
        """Verify output path, inspected month, and log count."""
        download_dir = str(tmp_path / "download")
        save_dir = str(tmp_path / "save")
        os.makedirs(download_dir)
        os.makedirs(save_dir)

        template_name = f"{cfg.HWPX_REPORT_BASE}_202603.hwpx"
        Path(os.path.join(download_dir, template_name)).touch()

        mocker.patch("src.main.print_header")
        mocker.patch("src.main.print_info")
        mocker.patch(
            "src.main.discover_and_run_checkers",
            return_value=CheckerResult(5000),
        )
        mocker.patch("src.main.print_zip_header")
        mocker.patch("src.main.zip_files_by_prefix")
        mocker.patch("src.main.print_summary")
        mock_generate = mocker.patch("src.main.generate_hwpx_report")

        main._run_inspection(download_dir, save_dir, "202603")

        args = mock_generate.call_args
        # output_path should be in save_dir
        output_path = args[1].get("output_path") or args[0][1]
        assert output_path.startswith(save_dir)
        assert output_path.endswith(".hwpx")
        assert args[1]["prev_month"] == "202603"
        # log_count
        log_count = args[1].get("log_count") or args[0][3]
        assert log_count == 5000

    def test_hwpx_generation_error_handled(self, mocker, tmp_path):
        """HWPX generation errors are caught and reported."""
        download_dir = str(tmp_path / "download")
        save_dir = str(tmp_path / "save")
        os.makedirs(download_dir)
        os.makedirs(save_dir)

        template_name = f"{cfg.HWPX_REPORT_BASE}_202603.hwpx"
        Path(os.path.join(download_dir, template_name)).touch()

        mocker.patch("src.main.print_header")
        mocker.patch("src.main.print_info")
        mocker.patch(
            "src.main.discover_and_run_checkers",
            return_value=CheckerResult(100),
        )
        mocker.patch("src.main.print_zip_header")
        mocker.patch("src.main.zip_files_by_prefix")
        mocker.patch("src.main.print_summary")
        mocker.patch(
            "src.main.generate_hwpx_report",
            side_effect=Exception("HWPX write failed"),
        )
        mock_print_error = mocker.patch("src.main.print_error")

        main._run_inspection(download_dir, save_dir, "202603")

        mock_print_error.assert_called_once()
        assert "HWPX" in mock_print_error.call_args[0][0]


def test_rerun_reloads_changed_input(tmp_path, mocker, sample_ncmarm001_df):
    source = tmp_path / f"{cfg.NCMARM001_FILE_PREFIX}202604.xlsx"
    mocker.patch("src.utils.datetime").today.return_value = datetime(2026, 4, 1)
    for rows in (2, 1):
        sample_ncmarm001_df.head(rows).to_excel(source, index=False)
        output = tmp_path / str(rows)
        output.mkdir()
        main._run_inspection(str(tmp_path), str(output), "202603")
        merged = output / f"{cfg.NCMARM001_REPORT_BASE}_202603.xlsx"
        assert len(pd.read_excel(merged, engine="openpyxl")) == rows


def test_summary_lists_unperformed_checks(tmp_path, capsys):
    source = tmp_path / f"{cfg.LOGIN_LOG_FILE_PREFIX}{datetime.today():%Y%m}.xlsx"
    pd.DataFrame(
        {
            cfg.COL_EMPLOYEE_ID: ["example"],
            cfg.COL_ACCESS_TIME: [datetime(2026, 3, 10, 10)],
        }
    ).to_excel(source, index=False)
    output = tmp_path / "reports"
    output.mkdir()

    main._run_inspection(str(tmp_path), str(output), "202603")

    summary = capsys.readouterr().out.split("작업 완료")[-1]
    assert "모든 작업이 완료되었습니다" not in summary
    assert "점검하지 못한 항목" in summary
    assert "3개 이상 IP 사용" in summary
    assert "'IP' 컬럼을 찾을 수 없습니다" in summary
    assert cfg.PERSONAL_INFO_REPORT_BASE in summary


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        ("missing", "시작하는 파일을 찾을 수 없습니다"),
        ("corrupt", "입력 파일을 읽지 못했습니다"),
        ("save", "병합 파일을 저장하지 못했습니다"),
    ],
)
@pytest.mark.parametrize(
    ("prefix", "base"),
    [
        (cfg.LOGIN_LOG_FILE_PREFIX, cfg.LOGIN_CHECK_REPORT_BASE),
        (cfg.PERSONAL_INFO_ACCESS_LOG_PREFIX, cfg.PERSONAL_INFO_REPORT_BASE),
        (cfg.PERSONAL_INFO_DOWNLOAD_REASON_PREFIX, cfg.DOWNLOAD_REASON_REPORT_BASE),
        (cfg.NCMARM001_FILE_PREFIX, cfg.NCMARM001_REPORT_BASE),
    ],
)
def test_unperformed_reason_names_the_actual_failure(
    tmp_path, mocker, sample_personal_access_df, prefix, base, failure, reason
):
    source = tmp_path / f"{prefix}{datetime.today():%Y%m}.xlsx"
    if failure == "corrupt":
        source.write_bytes(b"not a workbook")
    elif failure == "save":
        sample_personal_access_df.assign(등록자신분번호="1").to_excel(
            source, index=False
        )
        mocker.patch(
            "src.utils.save_excel_with_autofit", side_effect=OSError("disk full")
        )

    result = main.discover_and_run_checkers(str(tmp_path), str(tmp_path), "202603")

    (entry,) = [item for item in result.not_run if item.startswith(f"{base}: ")]
    assert reason in entry
    assert not [finding for finding in result.outcomes if finding[0] == base]


def test_template_lookup_failure_keeps_summary(tmp_path, mocker, capsys):
    result = CheckerResult(7, not_run=["skipped check"])
    mocker.patch("src.main.discover_and_run_checkers", return_value=result)
    mocker.patch("src.main._find_hwpx_template", side_effect=PermissionError("denied"))

    assert main._run_inspection(str(tmp_path), str(tmp_path), "202603") == 1

    output = capsys.readouterr().out
    assert "denied" in output
    summary = output.partition("작업 결과")[2]
    assert "skipped check" in summary
    assert "생성 실패: HWPX" in summary
    assert "합계: 7건" in summary


@pytest.mark.parametrize("failure", ["ZIP", "HWPX"])
def test_output_failure_summary(tmp_path, mocker, monkeypatch, capsys, failure):
    monkeypatch.setenv("DOWNLOAD_DIR", str(tmp_path))
    monkeypatch.setenv("SAVE_DIR", str(tmp_path / "reports"))
    mocker.patch("src.main.discover_and_run_checkers", return_value=CheckerResult(7))
    (tmp_path / f"{cfg.HWPX_REPORT_BASE}.hwpx").touch()
    if failure == "ZIP":
        mocker.patch("src.main.zip_files_by_prefix", side_effect=OSError("disk full"))
        ledger = mocker.patch("src.main.generate_hwpx_report")

    assert main.main() == 1
    assert not list((tmp_path / "reports").glob("*/.run-001"))

    output = capsys.readouterr().out
    assert "모든 작업이 완료되었습니다" not in output
    summary = output.partition("작업 결과")[2]
    assert f"생성 실패: {failure}" in summary
    assert "점검하지 못한 항목" not in summary
    assert "합계: 7건" in summary
    if failure == "ZIP":
        ledger.assert_called_once()


def test_summary_without_template(tmp_path, mocker, capsys):
    mocker.patch("src.main.discover_and_run_checkers", return_value=CheckerResult(7))

    main._run_inspection(str(tmp_path), str(tmp_path), "202603")

    assert "모든 작업이 완료되었습니다" in capsys.readouterr().out


def test_empty_run_releases_month_folder_for_first_report(
    tmp_path, monkeypatch, sample_login_df
):
    output = tmp_path / "reports"
    monkeypatch.setenv("DOWNLOAD_DIR", str(tmp_path))
    monkeypatch.setenv("SAVE_DIR", str(output))

    assert main.main() == 0
    (month,) = output.iterdir()
    source = tmp_path / f"{cfg.LOGIN_LOG_FILE_PREFIX}{datetime.today():%Y%m}.xlsx"
    sample_login_df.to_excel(source, index=False)
    assert main.main() == 0

    assert (month / f"{cfg.LOGIN_CHECK_REPORT_BASE}_{month.name}.xlsx").is_file()
    assert not (month / "run-002").exists()
