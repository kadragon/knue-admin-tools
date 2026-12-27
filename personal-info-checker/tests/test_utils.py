"""
Tests for utils module.

GENERATED FROM SPEC-test-coverage-improvement-1
Trace: SPEC-test-coverage-improvement-1, TEST-utils-1
"""

import os
import zipfile
from datetime import datetime

import openpyxl
import pandas as pd
import pytest
from openpyxl.styles import Border

from src import config as cfg
from src import utils
from src.checkers import download_reason_checker, login_checker, personal_file_checker


class TestGetPrevMonthYyyymm:
    def test_get_prev_month_yyyymm(self, mocker):
        # Mock datetime.today to return a fixed date
        mock_today = mocker.patch("src.utils.datetime")
        mock_today.today.return_value = datetime(2023, 10, 15)
        mock_today.return_value = datetime

        result = utils.get_prev_month_yyyymm()
        assert result == "202309"


class TestMakeSaveDir:
    def test_overlapping_first_runs_reserve_distinct_directories(self, tmp_path):
        first = utils.make_save_dir(str(tmp_path), "202603")
        # The second run starts before the first has published a workbook.
        second = utils.make_save_dir(str(tmp_path), "202603")

        assert first == str(tmp_path / "202603")
        assert second == os.path.join(first, "run-002")

    @pytest.mark.parametrize("report", ["report.zip", "ledger.hwpx"])
    def test_reruns_never_reuse_an_existing_directory(self, tmp_path, report):
        month = tmp_path / "202603"
        month.mkdir()
        (month / report).touch()
        for index in (2, 3):
            path = utils.make_save_dir(str(tmp_path), "202603")
            assert path == str(month / f"run-{index:03d}")
            assert os.path.isdir(path)

    def test_finder_metadata_is_not_a_report(self, tmp_path):
        month = tmp_path / "202603"
        month.mkdir()
        (month / ".DS_Store").touch()
        assert utils.make_save_dir(str(tmp_path), "202603") == str(month)

    def test_make_save_dir_creates_dir(self, temp_dir):
        base_dir = temp_dir
        result = utils.make_save_dir(base_dir, "202309")
        expected = os.path.join(base_dir, "202309")
        assert result == expected
        assert os.path.exists(expected)

    def test_make_save_dir_existing_dir(self, temp_dir):
        base_dir = temp_dir
        existing_dir = os.path.join(base_dir, "202309")
        os.makedirs(existing_dir)
        result = utils.make_save_dir(base_dir, "202309")
        assert result == existing_dir


def _read_layout(path: str) -> dict[tuple[str, str], object]:
    """Map (coordinate, property) of a one-sheet xlsx to its saved value."""
    wb = openpyxl.load_workbook(path)
    ws = wb.active
    layout: dict[tuple[str, str], object] = {}
    for row in ws.iter_rows():
        height = ws.row_dimensions[row[0].row].height
        layout[(f"row {row[0].row}", "height")] = height
        for cell in row:
            layout[(cell.coordinate, "value")] = (type(cell.value), cell.value)
            layout[(cell.coordinate, "alignment")] = (
                cell.alignment.horizontal,
                cell.alignment.vertical,
            )
            layout[(cell.coordinate, "wrap_text")] = cell.alignment.wrap_text
            for name in ("left", "right", "top", "bottom"):
                side = getattr(cell.border, name)
                # The alpha digits before RRGGBB differ between xlsx writers.
                layout[(cell.coordinate, f"border.{name}")] = (
                    (side.style, side.color.rgb[-6:]) if side and side.style else None
                )
    for column in ws.iter_cols(max_row=1):
        letter = column[0].column_letter
        layout[(f"column {letter}", "width")] = ws.column_dimensions[letter].width
    wb.close()
    return layout


def _layout_differences(
    expected: dict[tuple[str, str], object], actual: dict[tuple[str, str], object]
) -> list[str]:
    """Describe every property that differs, with its coordinate."""
    return [
        f"{where} {name}: expected {expected.get((where, name))!r}, "
        f"got {actual.get((where, name))!r}"
        for where, name in sorted(expected.keys() | actual.keys())
        if expected.get((where, name)) != actual.get((where, name))
    ]


class TestSaveExcelWithAutofit:
    def test_save_excel_with_autofit(self, temp_dir, sample_personal_access_df):
        path = os.path.join(temp_dir, "test.xlsx")
        utils.save_excel_with_autofit(sample_personal_access_df, path)
        assert os.path.exists(path)
        # Check if it's a valid Excel file by reading it back
        df_read = pd.read_excel(path, engine="openpyxl")
        pd.testing.assert_frame_equal(df_read, sample_personal_access_df)

    @pytest.mark.parametrize("text", ["=1+1", "#REF!"])
    def test_preserve_literal_cells(self, tmp_path, text):
        path = tmp_path / "report.xlsx"
        df = pd.DataFrame({cfg.COL_DOWNLOAD_REASON: [text]})

        utils.save_excel_with_autofit(df, str(path))

        cell = openpyxl.load_workbook(path).active["A2"]
        assert (cell.value, cell.data_type) == (text, "s")

    def test_save_excel_with_autofit_applies_korus_style(self, temp_dir):
        """Test that save_excel_with_autofit applies KORUS-style formatting."""
        df = pd.DataFrame({"A": [1, 2, 3], "B": ["x", "y", "z"]})
        path = os.path.join(temp_dir, "test.xlsx")

        utils.save_excel_with_autofit(df, path)

        wb = openpyxl.load_workbook(path)
        ws = wb.active

        # Header formatting
        header_cell = ws.cell(row=1, column=1)
        assert header_cell.font.name == "Pretendard"
        assert header_cell.font.size == 12
        assert header_cell.fill.start_color.rgb == "00F4F4F4"
        assert header_cell.alignment.horizontal == "center"
        assert header_cell.alignment.wrap_text is True

        # Data formatting
        data_cell = ws.cell(row=2, column=1)
        assert data_cell.font.name == "Pretendard"
        assert data_cell.font.size == 11

        # Row heights
        assert ws.row_dimensions[1].height == 30
        assert ws.row_dimensions[2].height == 27

        wb.close()

    LONG_REASON = "합성 자료: 점검 보고서에 쓸 긴 다운로드 사유입니다. " * 2

    @pytest.fixture
    def mixed_report(self, temp_dir):
        """A saved synthetic table with long Korean text, numbers and blanks."""
        df = pd.DataFrame(
            {
                "번호": [1, 2, 3],
                "사유": [self.LONG_REASON, None, "짧은 사유"],
                "비율": [0.5, 12.25, None],
            }
        )
        path = os.path.join(temp_dir, "mixed.xlsx")
        utils.save_excel_with_autofit(df, path)
        return path

    @pytest.fixture
    def mixed_layout(self):
        """The layout that ``mixed_report`` must keep, written out by hand."""
        line = ("thin", "E5E5E5")
        rows = [
            ("번호", "사유", "비율"),
            (1, self.LONG_REASON, 0.5),
            (2, None, 12.25),
            (3, "짧은 사유", None),
        ]
        layout: dict[tuple[str, str], object] = {
            ("column A", "width"): 6,
            ("column B", "width"): 55,
            ("column C", "width"): 7,
        }
        for number, values in enumerate(rows, start=1):
            header = number == 1
            layout[(f"row {number}", "height")] = 30 if header else 27
            for letter, value in zip("ABC", values, strict=True):
                cell = f"{letter}{number}"
                left_aligned = letter == "B" and not header
                layout[(cell, "value")] = (type(value), value)
                layout[(cell, "alignment")] = (
                    "left" if left_aligned else "center",
                    "center",
                )
                layout[(cell, "wrap_text")] = True
                layout[(cell, "border.left")] = line if letter == "A" else None
                layout[(cell, "border.right")] = line
                layout[(cell, "border.top")] = line if header else None
                layout[(cell, "border.bottom")] = line
        return layout

    def test_saved_values_and_layout_stay_fixed(self, mixed_report, mixed_layout):
        assert _layout_differences(mixed_layout, _read_layout(mixed_report)) == []

    def test_layout_check_names_the_cell_that_lost_its_border(
        self, mixed_report, mixed_layout
    ):
        wb = openpyxl.load_workbook(mixed_report)
        wb.active["B3"].border = Border()
        wb.save(mixed_report)

        assert _layout_differences(mixed_layout, _read_layout(mixed_report)) == [
            "B3 border.bottom: expected ('thin', 'E5E5E5'), got None",
            "B3 border.right: expected ('thin', 'E5E5E5'), got None",
        ]


class TestFindExcelFiles:
    def test_find_excel_files(self, temp_dir):
        # Create test files
        os.makedirs(temp_dir, exist_ok=True)
        open(os.path.join(temp_dir, "test.xlsx"), "w").close()
        open(os.path.join(temp_dir, "test.xls"), "w").close()
        open(os.path.join(temp_dir, "other.txt"), "w").close()

        result = utils._find_excel_files(temp_dir, "test")
        assert len(result) == 2
        assert "test.xlsx" in result
        assert "test.xls" in result

    def test_find_excel_files_no_files(self, temp_dir):
        with pytest.raises(OSError, match="시작하는 파일을 찾을 수 없습니다"):
            utils._find_excel_files(temp_dir, "test")

    def test_find_excel_files_invalid_dir(self):
        """Test _find_excel_files with invalid directory (line 109)."""
        with pytest.raises(EnvironmentError) as exc_info:
            utils._find_excel_files("/nonexistent/path", "test")
        assert "다운로드 디렉토리를 찾을 수 없습니다" in str(exc_info.value)


class TestMergeAndPreprocessFiles:
    def test_merge_and_preprocess_files(self, temp_dir, sample_personal_access_df):
        # Create a test Excel file
        file_path = os.path.join(temp_dir, "test.xlsx")
        sample_personal_access_df.to_excel(file_path, index=False)

        result = utils._merge_and_preprocess_files(["test.xlsx"], temp_dir)
        assert result is not None
        pd.testing.assert_frame_equal(result, sample_personal_access_df)

    def test_merge_and_preprocess_files_xls_format(self, temp_dir, mocker):
        """Test _merge_and_preprocess_files with .xls file (line 130)."""
        df = pd.DataFrame({"접속일시": ["2023-09-01 10:00:00"], "교번": ["12345"]})
        os.path.join(temp_dir, "test.xls")

        # Since xlwt is not installed, we'll mock the read_excel call
        # to simulate reading an .xls file
        mock_read = mocker.patch("pandas.read_excel", return_value=df)

        result = utils._merge_and_preprocess_files(["test.xls"], temp_dir)

        # Verify that read_excel was called with engine="xlrd" for .xls files
        mock_read.assert_called_once()
        call_args = mock_read.call_args
        assert call_args.kwargs.get("engine") == "xlrd"

        assert result is not None

    def test_merge_and_preprocess_files_exception(self, temp_dir, mocker, capsys):
        """Test _merge_and_preprocess_files with file read exception (lines 132-134)."""
        # Create a file that will cause an exception
        file_path = os.path.join(temp_dir, "corrupt.xlsx")
        with open(file_path, "w") as f:
            f.write("corrupt data")

        with pytest.raises(ValueError, match="입력 파일을 읽지 못했습니다"):
            utils._merge_and_preprocess_files(["corrupt.xlsx"], temp_dir)

        captured = capsys.readouterr()
        assert "오류 발생" in captured.out or len(captured.out) > 0

    @pytest.mark.parametrize("alias", ["접근일시", "일시"])
    def test_merge_and_preprocess_files_alt_access_time(self, temp_dir, alias):
        df = pd.DataFrame({alias: ["2023-09-01 10:00:00"], "교번": ["12345"]})
        file_path = os.path.join(temp_dir, "test.xlsx")
        df.to_excel(file_path, index=False)

        result = utils._merge_and_preprocess_files(["test.xlsx"], temp_dir)
        assert result is not None
        assert "접속일시" in result.columns
        assert alias not in result.columns
        assert result.loc[0, "접속일시"] == pd.Timestamp("2023-09-01 10:00:00")

    def test_merge_and_preprocess_files_both_id_columns(self, temp_dir, capsys):
        """Test warning when both '교번' and '신분번호' exist (lines 162-166)."""
        df = pd.DataFrame(
            {
                "접속일시": ["2023-09-01 10:00:00"],
                "교번": ["12345"],
                "신분번호": ["67890"],
            }
        )
        file_path = os.path.join(temp_dir, "test.xlsx")
        df.to_excel(file_path, index=False)

        result = utils._merge_and_preprocess_files(["test.xlsx"], temp_dir)

        assert result is not None
        assert "교직원ID" in result.columns
        # Should print warning
        captured = capsys.readouterr()
        assert "경고" in captured.out or "교번" in captured.out

    def test_merge_and_preprocess_files_sinbun_only(self, temp_dir):
        """Test renaming '신분번호' to '교직원ID' (lines 169-170)."""
        df = pd.DataFrame({"접속일시": ["2023-09-01 10:00:00"], "신분번호": ["67890"]})
        file_path = os.path.join(temp_dir, "test.xlsx")
        df.to_excel(file_path, index=False)

        result = utils._merge_and_preprocess_files(["test.xlsx"], temp_dir)

        assert result is not None
        assert "교직원ID" in result.columns
        assert "신분번호" not in result.columns

    @pytest.mark.parametrize(
        "column", ["교직원ID", "교번", "신분번호", "등록자신분번호"]
    )
    def test_preserve_text_ids(self, temp_dir, column):
        pd.DataFrame({column: ["00123", "123"]}).to_excel(
            f"{temp_dir}/ids.xlsx", index=False
        )
        key = (
            cfg.COL_REGISTRANT_ID
            if column == cfg.COL_REGISTRANT_ID
            else cfg.COL_EMPLOYEE_ID
        )

        result = utils._merge_and_preprocess_files(["ids.xlsx"], temp_dir, key)

        assert result[key].tolist() == ["00123", "123"]

    @pytest.mark.parametrize("column", ["교번", "신분번호", "등록자신분번호"])
    def test_merge_and_preprocess_files_id_text(self, temp_dir, column):
        """IDs read as float, int or padded text load as the same text."""
        # pandas drops a fully blank row, so the blank ID needs a second column.
        pd.DataFrame({column: [1001, None], "a": 1}).to_excel(
            f"{temp_dir}/a.xlsx", index=False
        )
        pd.DataFrame({column: [1001]}).to_excel(f"{temp_dir}/b.xlsx", index=False)
        pd.DataFrame({column: ["1001 "]}).to_excel(f"{temp_dir}/c.xlsx", index=False)

        result = utils._merge_and_preprocess_files(
            ["a.xlsx", "b.xlsx", "c.xlsx"],
            temp_dir,
            column if column == cfg.COL_REGISTRANT_ID else cfg.COL_EMPLOYEE_ID,
        )

        ids = result.iloc[:, 0]
        assert ids.dropna().tolist() == ["1001"] * 3
        assert ids.isna().tolist() == [False, True, False, False]

    @pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0)])
    def test_load_source_mixed_headers(self, temp_dir, order):
        """Files of one log may use different headers for the ID and time."""
        headers = [("교직원ID", "접속일시"), ("교번", "접근일시"), ("신분번호", "일시")]
        prefix = f"log_{datetime.today():%Y%m}"
        for number, (id_col, time_col) in enumerate(headers):
            pd.DataFrame(
                {id_col: [1001 + number], time_col: ["2023-09-01 10:00:00"]}
            ).to_excel(f"{temp_dir}/{prefix}_{order[number]}.xlsx", index=False)

        result = utils.load_source(temp_dir, "log_", "report")

        assert sorted(result.columns) == ["교직원ID", "접속일시"]
        assert sorted(result["교직원ID"]) == ["1001", "1002", "1003"]
        assert result["접속일시"].notna().all()

    def test_load_source_unknown_id_header(self, temp_dir):
        prefix = f"log_{datetime.today():%Y%m}"
        pd.DataFrame({"교번": [1001]}).to_excel(
            f"{temp_dir}/{prefix}_1.xlsx", index=False
        )
        pd.DataFrame({"사번": [1002]}).to_excel(
            f"{temp_dir}/{prefix}_2.xlsx", index=False
        )

        with pytest.raises(utils.SourceError, match="ID 컬럼.*교번.*신분번호"):
            utils.load_source(temp_dir, "log_", "report")

    @pytest.mark.parametrize(
        "id_column, header, other",
        [
            (cfg.COL_EMPLOYEE_ID, "교번", "등록자신분번호"),
            (cfg.COL_REGISTRANT_ID, "등록자신분번호", "교번"),
        ],
    )
    def test_load_source_requires_the_id_of_the_log(
        self, temp_dir, id_column, header, other
    ):
        prefix = f"log_{datetime.today():%Y%m}"
        for number, column in enumerate((header, other)):
            pd.DataFrame({column: [1001]}).to_excel(
                f"{temp_dir}/{prefix}_{number}.xlsx", index=False
            )

        with pytest.raises(utils.SourceError, match=f"ID 컬럼.*{id_column}"):
            utils.load_source(temp_dir, "log_", "report", id_column)

    def test_cached_source_still_requires_the_id(self, temp_dir):
        pd.DataFrame({"교번": [1001]}).to_excel(
            f"{temp_dir}/log_{datetime.today():%Y%m}.xlsx", index=False
        )
        utils.load_source(temp_dir, "log_", "report")

        with pytest.raises(utils.SourceError, match="ID 컬럼"):
            utils.load_source(temp_dir, "log_", "report", cfg.COL_REGISTRANT_ID)

    def test_load_source_ignores_other_id_columns(self, temp_dir):
        prefix = f"log_{datetime.today():%Y%m}"
        pd.DataFrame({"등록자신분번호": [1], "교번": [2]}).to_excel(
            f"{temp_dir}/{prefix}_1.xlsx", index=False
        )
        pd.DataFrame({"등록자신분번호": [3]}).to_excel(
            f"{temp_dir}/{prefix}_2.xlsx", index=False
        )

        result = utils.load_source(temp_dir, "log_", "report", cfg.COL_REGISTRANT_ID)

        assert sorted(result[cfg.COL_REGISTRANT_ID]) == ["1", "3"]

    def test_space_only_ids_are_missing(self, temp_dir, mocker, capsys):
        # xlrd keeps the spaces of a .xls cell.
        mocker.patch(
            "pandas.read_excel",
            return_value=pd.DataFrame({"교번": ["1001", " ", "  "]}),
        )

        result = utils._merge_and_preprocess_files(["a.xls"], temp_dir)

        assert result["교직원ID"].isna().tolist() == [False, True, True]
        assert "빈 행 2건" in capsys.readouterr().out

    def test_parse_errors_omit_file_content(self, temp_dir, capsys):
        # xlrd quotes the first bytes of a file that is not a workbook.
        with open(f"{temp_dir}/a.xls", "w") as f:
            f.write("John Doe, 1001")
        pd.DataFrame({"교번": [1], "일시": ["John Doe"]}).to_excel(
            f"{temp_dir}/b.xlsx", index=False
        )

        messages = ""
        for name in ("a.xls", "b.xlsx"):
            with pytest.raises(ValueError, match="읽지 못했습니다") as error:
                utils._merge_and_preprocess_files([name], temp_dir)
            messages += str(error.value)

        assert "John" not in messages + capsys.readouterr().out

    @pytest.mark.parametrize("failure", ["unreadable", "corrupt"])
    def test_read_error_omits_file_name(self, temp_dir, mocker, capsys, failure):
        name = "log_가나다.xlsx"
        path = os.path.join(temp_dir, name)
        with open(path, "w") as f:
            f.write("corrupt data")
        if failure == "unreadable":
            mocker.patch(
                "pandas.read_excel",
                side_effect=PermissionError(13, "Permission denied", path),
            )

        with pytest.raises(ValueError, match="입력 파일을 읽지 못했습니다") as error:
            utils._merge_and_preprocess_files([name], temp_dir)

        assert "가나다" not in str(error.value) + capsys.readouterr().out

    def test_colliding_sheet_names_stay_separate(self, temp_dir):
        path = os.path.join(temp_dir, "test.xlsx")
        long = "x" * 40
        names = ["A/B", "A:B", "a_b", long, long]
        sheets = [(name, pd.DataFrame({"n": [i]})) for i, name in enumerate(names)]

        utils.save_excel_with_autofit(sheets, path)

        wb = openpyxl.load_workbook(path)
        assert wb.sheetnames == ["A_B", "A_B_2", "a_b_3", "x" * 31, "x" * 29 + "_2"]
        assert [ws["A2"].value for ws in wb.worksheets] == [0, 1, 2, 3, 4]
        wb.close()


class TestLoadAndSaveSource:
    def test_reads_only_files_of_the_current_month(
        self, temp_dir, sample_personal_access_df, mocker
    ):
        mocker.patch("src.utils.datetime").today.return_value = datetime(2023, 9, 1)
        for month, rows in (("202309", 3), ("202308", 1)):
            sample_personal_access_df.head(rows).to_excel(
                os.path.join(temp_dir, f"prefix_{month}.xlsx"), index=False
            )

        assert len(utils.load_source(temp_dir, "prefix_", "report")) == 3

    def test_missing_directory_is_a_source_error(self):
        with pytest.raises(utils.SourceError) as exc_info:
            utils.load_source("/nonexistent", "prefix_", "report")
        assert exc_info.value.report_base == "report"
        assert "다운로드 디렉토리" in exc_info.value.reason

    def test_save_failure_leaves_no_file(
        self, temp_dir, sample_personal_access_df, mocker
    ):
        mocker.patch.object(
            pd.DataFrame, "to_excel", side_effect=Exception("Save failed")
        )
        save_dir = os.path.join(temp_dir, "save")

        with pytest.raises(utils.SourceError, match="병합 파일을 저장하지 못했습니다"):
            utils.run_pipeline(
                sample_personal_access_df, [], "report", save_dir, "202309"
            )

        assert not os.listdir(save_dir)


class TestSaveFailureReason:
    # A control character makes openpyxl quote the whole cell in its error.
    FRAME = pd.DataFrame({"성명": ["가나다\x01"]})

    def test_merged_workbook(self, temp_dir):
        with pytest.raises(utils.SourceError) as error:
            utils.run_pipeline(self.FRAME, [], "report", temp_dir, "202309")

        assert "IllegalCharacterError" in error.value.reason
        assert "가나다" not in error.value.reason

    def test_finding_workbook(self, temp_dir, capsys):
        checks = [utils.CheckSpec(lambda _: self.FRAME, "suffix", "검사")]
        source = pd.DataFrame({"n": [1]})

        result = utils.run_pipeline(source, checks, "report", temp_dir, "202309")

        (entry,) = result.not_run
        assert "IllegalCharacterError" in entry
        assert "가나다" not in entry + capsys.readouterr().out

    def test_file_error_keeps_the_system_reason(self, temp_dir, mocker):
        mocker.patch(
            "src.utils.os.replace",
            side_effect=PermissionError(13, "Permission denied", "가나다.xlsx"),
        )

        with pytest.raises(utils.SourceError) as error:
            utils.run_pipeline(
                pd.DataFrame({"n": [1]}), [], "report", temp_dir, "202309"
            )

        assert "Permission denied" in error.value.reason
        assert "가나다" not in error.value.reason


class TestZipFilesByPrefix:
    def test_zip_files_by_prefix(self, tmp_path):
        files = {"[붙임2]file1.xlsx": b"first", "[붙임2]file2.xlsx": b"second"}
        for name, data in files.items():
            (tmp_path / name).write_bytes(data)
        (tmp_path / "other.xlsx").touch()

        utils.zip_files_by_prefix(str(tmp_path), ["[붙임2"])

        with zipfile.ZipFile(tmp_path / "[붙임2.zip") as archive:
            assert sorted(archive.namelist()) == sorted(files)
            for name, data in files.items():
                assert archive.read(name) == data

    def test_zip_failure_leaves_no_partial_archive(self, tmp_path, mocker):
        first = tmp_path / "report1.xlsx"
        first.write_bytes(b"first")
        # The second workbook disappears between listing and opening it.
        mocker.patch("src.utils.os.listdir", return_value=[first.name, "report2.xlsx"])

        with pytest.raises(FileNotFoundError):
            utils.zip_files_by_prefix(str(tmp_path), ["report"])

        assert not (tmp_path / "report.zip").exists()

    def test_zip_files_by_prefix_no_match(self, temp_dir, capsys):
        """Test zip_files_by_prefix when no files match prefix (lines 238-239)."""
        save_dir = temp_dir
        # Create file that doesn't match
        open(os.path.join(save_dir, "other.xlsx"), "w").close()

        utils.zip_files_by_prefix(save_dir, ["[붙임9]"])

        # Should print warning
        captured = capsys.readouterr()
        assert "WARNING" in captured.out or "없음" in captured.out


class TestFilterByTimeConditions:
    def test_filter_by_time_conditions_off_hours(self, sample_login_df):
        result = utils.filter_by_time_conditions(sample_login_df, off_hours=(23, 7))
        # Sample data has times in business hours, result should be empty or filtered
        assert isinstance(result, pd.DataFrame)

    def test_filter_by_time_conditions_holidays(self, sample_login_df, mocker):
        # Mock holidays
        mock_holidays = mocker.patch("src.utils.holidays.KR")
        mock_holidays.return_value = []

        result = utils.filter_by_time_conditions(sample_login_df, days_off=True)
        assert isinstance(result, pd.DataFrame)


class TestRunPipeline:
    FRAME = pd.DataFrame({"n": [1, 2, 3]})

    def test_writes_the_source_and_every_finding(self, temp_dir, capsys):
        checks = [
            utils.CheckSpec(lambda df: df.head(1), "one", "한 표"),
            utils.CheckSpec(lambda df: df.head(0), "none", "빈 표"),
            utils.CheckSpec(lambda df: [("a", df), ("b", df)], "many", "여러 표"),
            utils.CheckSpec(lambda _: [], "nobody", "빈 목록"),
        ]
        save_dir = os.path.join(temp_dir, "new")

        result = utils.run_pipeline(self.FRAME, checks, "base", save_dir, "202309")

        assert result.record_count == 3
        assert result.not_run == []
        assert result.outcomes == {
            ("base", "one"): True,
            ("base", "none"): False,
            ("base", "many"): True,
            ("base", "nobody"): False,
        }
        rows = {
            name: {
                sheet: len(df)
                for sheet, df in pd.read_excel(
                    os.path.join(save_dir, name), engine="openpyxl", sheet_name=None
                ).items()
            }
            for name in os.listdir(save_dir)
        }
        assert rows == {
            "base_202309.xlsx": {"Sheet1": 3},
            "base(one)_202309.xlsx": {"Sheet1": 1},
            "base(many)_202309.xlsx": {"a": 3, "b": 3},
        }
        assert [line.strip() for line in capsys.readouterr().out.splitlines()] == [
            "▶ base 원본 데이터: 3건",
            "▶ 모든 파일을 합쳐 'base_202309.xlsx'(으)로 저장했습니다.",
            "[검출] 한 표 -> 저장 파일: base(one)_202309.xlsx",
            "[양호] 빈 표",
            "[검출] 여러 표 (2명) -> 저장 파일: base(many)_202309.xlsx",
            "[양호] 빈 목록",
        ]

    def test_no_check_runs_without_the_source_workbook(self, temp_dir, mocker):
        mocker.patch("src.utils._write_workbook", side_effect=OSError("disk full"))
        check = mocker.Mock()

        with pytest.raises(utils.SourceError):
            utils.run_pipeline(
                self.FRAME,
                [utils.CheckSpec(check, "suffix", "검사")],
                "base",
                temp_dir,
                "202309",
            )

        check.assert_not_called()


@pytest.mark.parametrize(
    ("base", "suffix", "expected"),
    [
        (
            cfg.LOGIN_CHECK_REPORT_BASE,
            cfg.LOGIN_REPORT_OFF_HOURS_SUFFIX,
            "[붙임2] 코러스 사용자 접근 기록(업무시간외)_202603.xlsx",
        ),
        (
            cfg.PERSONAL_INFO_REPORT_BASE,
            cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_VIEWS_SUFFIX,
            "[붙임3] 개인정보 접속 기록_202603(1000건이상조회).xlsx",
        ),
    ],
)
def test_finding_filename(base, suffix, expected):
    assert cfg.finding_filename(base, suffix, "202603") == expected


@pytest.mark.parametrize(
    ("checker", "prefix", "base", "fixture", "missing", "skipped", "completed"),
    [
        (
            login_checker,
            cfg.LOGIN_LOG_FILE_PREFIX,
            cfg.LOGIN_CHECK_REPORT_BASE,
            "sample_login_df",
            cfg.COL_IP,
            1,
            2,
        ),
        (
            login_checker,
            cfg.LOGIN_LOG_FILE_PREFIX,
            cfg.LOGIN_CHECK_REPORT_BASE,
            "sample_login_df",
            cfg.COL_ACCESS_TIME,
            3,
            0,
        ),
        (
            personal_file_checker,
            cfg.PERSONAL_INFO_ACCESS_LOG_PREFIX,
            cfg.PERSONAL_INFO_REPORT_BASE,
            "sample_personal_access_df",
            cfg.COL_JOB_PERFORMANCE,
            2,
            1,
        ),
        (
            download_reason_checker,
            cfg.PERSONAL_INFO_DOWNLOAD_REASON_PREFIX,
            cfg.DOWNLOAD_REASON_REPORT_BASE,
            "sample_download_df",
            cfg.COL_DOWNLOAD_REASON,
            1,
            3,
        ),
    ],
    ids=["ip", "time", "job", "reason"],
)
def test_missing_header_in_one_export(
    tmp_path, request, checker, prefix, base, fixture, missing, skipped, completed
):
    frame = request.getfixturevalue(fixture)
    source = f"{prefix}{datetime.today():%Y%m}"
    frame.iloc[:1].to_excel(tmp_path / f"{source}01.xlsx", index=False)
    frame.iloc[1:].drop(columns=missing).to_excel(
        tmp_path / f"{source}02.xlsx", index=False
    )

    result = checker.run_check(str(tmp_path), str(tmp_path), "202309")

    assert len(result.not_run) == skipped
    assert all(missing in reason for reason in result.not_run)
    assert len(result.outcomes) == completed
    merged = pd.read_excel(tmp_path / f"{base}_202309.xlsx", engine="openpyxl")
    assert len(merged) == result.record_count == len(frame)
    assert merged[missing].notna().sum() == 1


def test_empty_export_and_blank_cell_do_not_hide_a_header(tmp_path, sample_login_df):
    source = f"{cfg.LOGIN_LOG_FILE_PREFIX}{datetime.today():%Y%m}"
    sample_login_df.iloc[:0].drop(columns=cfg.COL_IP).to_excel(
        tmp_path / f"{source}01.xlsx", index=False
    )
    sample_login_df.loc[0, cfg.COL_IP] = None
    sample_login_df.rename(columns={cfg.COL_ACCESS_TIME: "일시"}).to_excel(
        tmp_path / f"{source}02.xlsx", index=False
    )

    result = login_checker.run_check(str(tmp_path), str(tmp_path), "202309")

    assert result.not_run == []
    assert len(result.outcomes) == 3


@pytest.mark.parametrize(
    "times",
    [
        ["20261224140000", "20261225150005"],
        [20261224140000, 20261225150005],
        ["2026-12-24 14:00", "2026-12-25 15:00:05"],
    ],
)
def test_access_times_keep_calendar_dates_and_precision(tmp_path, times):
    pd.DataFrame({"교번": ["A", "B"], "접근일시": times}).to_excel(
        tmp_path / "times.xlsx", index=False
    )

    rows = utils._merge_and_preprocess_files(["times.xlsx"], str(tmp_path))

    assert rows[cfg.COL_ACCESS_TIME].tolist() == [
        datetime(2026, 12, 24, 14),
        datetime(2026, 12, 25, 15, 0, 5),
    ]


@pytest.mark.parametrize("column", ["교직원ID", "교번", "신분번호", "등록자신분번호"])
def test_literal_ids_are_not_missing_values(tmp_path, column):
    pd.DataFrame({column: ["NA", "NULL", None], "row": [1, 2, 3]}).to_excel(
        tmp_path / "ids.xlsx", index=False
    )
    key = column if column == cfg.COL_REGISTRANT_ID else cfg.COL_EMPLOYEE_ID

    rows = utils._merge_and_preprocess_files(["ids.xlsx"], str(tmp_path), key)

    assert rows[key].dropna().tolist() == ["NA", "NULL"]
    assert pd.isna(rows[key].iloc[2])


@pytest.mark.parametrize("ascending", [False, True])
def test_day_first_access_dates_use_one_order_for_the_column(tmp_path, ascending):
    times = ["25/12/2026 10:00", "05/12/2026 10:00"]
    if ascending:
        times.reverse()
    pd.DataFrame({"교번": ["A", "B"], "일시": times}).to_excel(
        tmp_path / "times.xlsx", index=False
    )

    rows = utils._merge_and_preprocess_files(["times.xlsx"], str(tmp_path))

    expected = [datetime(2026, 12, 25, 10), datetime(2026, 12, 5, 10)]
    assert rows[cfg.COL_ACCESS_TIME].tolist() == (
        expected[::-1] if ascending else expected
    )


@pytest.mark.parametrize("blank", [None, " "])
def test_mixed_access_time_precision_with_blank_rows(tmp_path, blank):
    times = ["2026-12-01 10:00:00", blank, "2026-12-01 10:01"]
    pd.DataFrame({"교번": ["A", "B", "C"], "일시": times}).to_excel(
        tmp_path / "times.xlsx", index=False
    )

    rows = utils._merge_and_preprocess_files(["times.xlsx"], str(tmp_path))

    assert rows[cfg.COL_ACCESS_TIME].dropna().tolist() == [
        datetime(2026, 12, 1, 10),
        datetime(2026, 12, 1, 10, 1),
    ]
