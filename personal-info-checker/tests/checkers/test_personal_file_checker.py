"""
Tests for personal_file_checker module.

GENERATED FROM SPEC-test-coverage-improvement-1
Trace: SPEC-test-coverage-improvement-1, TEST-personal-file-checker-1
"""

import os

import openpyxl
import pandas as pd
import pytest

from src import config as cfg
from src.checkers import personal_file_checker as pfc


class TestFilterByJobMasterExcludeDetailId:
    def test_filter_hr_master_exclude_self(self, sample_personal_access_df):
        # Modify sample data to have HR master access
        df = sample_personal_access_df.copy()
        df.loc[0, "프로그램명"] = "인사마스터"
        df.loc[0, "상세내용"] = "sklstfNo=emp1&foo=bar"  # self access, excluded
        df.loc[1, "프로그램명"] = "인사마스터"
        df.loc[1, "상세내용"] = "sklstfNo=emp1"  # not self, included

        result = pfc._filter_by_job_master_exclude_detail_id(df)
        assert len(result) == 1
        assert result.iloc[0]["교직원ID"] == "emp2"

    def test_filter_no_hr_master(self, sample_personal_access_df):
        df = sample_personal_access_df.copy()
        df["프로그램명"] = "기타"

        result = pfc._filter_by_job_master_exclude_detail_id(df)
        assert result.empty

    def test_filter_skips_missing_or_empty_sklstfno(self, sample_personal_access_df):
        df = sample_personal_access_df.copy()
        df.loc[0, "프로그램명"] = "인사마스터"
        df.loc[0, "상세내용"] = "other details"  # no sklstfNo
        df.loc[1, "프로그램명"] = "인사마스터"
        df.loc[1, "상세내용"] = "sklstfNo="  # empty sklstfNo

        result = pfc._filter_by_job_master_exclude_detail_id(df)
        assert result.empty

    def test_filter_missing_columns(self, sample_personal_access_df):
        df = sample_personal_access_df.drop(columns=["프로그램명"])

        with pytest.raises(ValueError):
            pfc._filter_by_job_master_exclude_detail_id(df)


class TestExtractAndSaveByJob:
    def test_extract_and_save_by_job_above_threshold(
        self, temp_dir, sample_personal_access_df, mocker
    ):
        mock_print_result = mocker.patch(
            "src.checkers.personal_file_checker.print_result"
        )

        df = sample_personal_access_df.copy()
        # Add more rows to exceed threshold
        for _ in range(1000):
            new_row = df.iloc[0].copy()
            new_row["교직원ID"] = "emp1"
            new_row["수행업무"] = "조회"
            df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)

        save_path = os.path.join(temp_dir, "test.xlsx")
        pfc._extract_and_save_by_job(df, save_path, "조회", 100, "수행업무")

        # Verify file was created
        assert os.path.exists(save_path)
        # Verify print_result was called with detection
        mock_print_result.assert_called_once()
        assert mock_print_result.call_args[1]["is_detected"] is True

    def test_extract_and_save_by_job_below_threshold(
        self, temp_dir, sample_personal_access_df, mocker
    ):
        mock_print_result = mocker.patch(
            "src.checkers.personal_file_checker.print_result"
        )

        df = sample_personal_access_df.copy()
        save_path = os.path.join(temp_dir, "test.xlsx")
        pfc._extract_and_save_by_job(df, save_path, "조회", 1000, "수행업무")

        # Verify file was NOT created
        assert not os.path.exists(save_path)
        # Verify print_result was called with no detection
        mock_print_result.assert_called_once_with(
            is_detected=False, description="조회 1000건 이상"
        )

    def test_extract_and_save_by_job_missing_columns(self, sample_personal_access_df):
        df = sample_personal_access_df.drop(columns=["교직원ID"])

        with pytest.raises(ValueError):
            pfc._extract_and_save_by_job(df, "path", "조회", 100, "수행업무")

    def test_extract_and_save_by_job_writes_only_job_specific_rows(
        self, temp_dir, sample_personal_access_df, mocker
    ):
        mocker.patch("src.checkers.personal_file_checker.print_result")

        df = sample_personal_access_df.copy()
        base_row = df.iloc[0].copy()
        base_row["교직원ID"] = "emp1"
        base_row["성명"] = "홍길동"

        save_rows = [dict(base_row, **{"수행업무": "저장"}) for _ in range(100)]
        view_rows = [dict(base_row, **{"수행업무": "조회"}) for _ in range(50)]
        df = pd.DataFrame(save_rows + view_rows)

        save_path = os.path.join(temp_dir, "test.xlsx")
        pfc._extract_and_save_by_job(df, save_path, "저장", 100, "수행업무")

        assert os.path.exists(save_path)
        wb = openpyxl.load_workbook(save_path)
        ws = wb.worksheets[0]
        headers = [cell.value for cell in ws[1]]
        job_col_idx = headers.index("수행업무")
        job_values = [row[job_col_idx].value for row in ws.iter_rows(min_row=2)]
        wb.close()

        assert all(v == "저장" for v in job_values), "시트에 '저장' 외 행이 포함됨"
        assert len(job_values) == 100

    def test_extract_and_save_by_job_long_sheet_name(
        self, temp_dir, sample_personal_access_df, mocker
    ):
        """Test _extract_and_save_by_job with very long employee name (line 236)."""
        mocker.patch("src.checkers.personal_file_checker.print_result")

        df = sample_personal_access_df.copy()
        # Create a very long name that will exceed SHEET_NAME_MAX_CHARS (31)
        very_long_name = "매우긴이름을가진직원입니다정말로긴이름"
        df.loc[0, "성명"] = very_long_name
        df.loc[0, "교직원ID"] = "employee123456"

        # Add more rows to exceed threshold
        for _ in range(1000):
            new_row = df.iloc[0].copy()
            df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)

        save_path = os.path.join(temp_dir, "test.xlsx")
        pfc._extract_and_save_by_job(df, save_path, "조회", 100, "수행업무")

        # Verify file was created
        assert os.path.exists(save_path)

        # Verify sheet name was truncated
        # Read the Excel file and check sheet names
        wb = openpyxl.load_workbook(save_path)
        sheet_names = wb.sheetnames

        # At least one sheet should exist
        assert len(sheet_names) > 0

        # Check that all sheet names are within the max length
        for sheet_name in sheet_names:
            assert len(sheet_name) <= cfg.SHEET_NAME_MAX_CHARS

        wb.close()


class TestRunCheck:
    def test_run_check_with_data(self, temp_dir, sample_personal_access_df, mocker):
        mocker.patch("src.checkers.personal_file_checker.print_checker_header")
        mocker.patch(
            "src.checkers.personal_file_checker.load_source",
            return_value=sample_personal_access_df,
        )
        mocker.patch(
            "src.checkers.personal_file_checker._filter_by_job_master_exclude_detail_id",
            return_value=pd.DataFrame(),
        )

        save_dir = temp_dir
        result = pfc.run_check("download_dir", save_dir, "202309")
        assert result.record_count == len(sample_personal_access_df)
        assert not result.not_run
        assert list(result.outcomes.values()) == [False] * 3

    def test_run_check_reports_threshold_reached(
        self, temp_dir, sample_personal_access_df, mocker
    ):
        mocker.patch(
            "src.checkers.personal_file_checker.load_source",
            return_value=sample_personal_access_df,
        )
        mocker.patch.object(cfg, "VIEW_THRESHOLD", 2)

        result = pfc.run_check("download_dir", temp_dir, "202309")

        base = cfg.PERSONAL_INFO_REPORT_BASE
        assert result.outcomes == {
            (base, cfg.PERSONAL_INFO_ACCESS_MASTER_SUFFIX): False,
            (base, cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_VIEWS_SUFFIX): True,
            (base, cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_SAVES_SUFFIX): False,
        }

    def _bulk_views(self, *names):
        return pd.DataFrame(
            [
                {
                    cfg.COL_EMPLOYEE_ID: f"E{number}",
                    cfg.COL_EMPLOYEE_NAME: name,
                    cfg.COL_PROGRAM_NAME: "기타",
                    cfg.COL_DETAIL_CONTENT: "",
                    cfg.COL_JOB_PERFORMANCE: "조회",
                    cfg.COL_ACCESS_TIME: pd.Timestamp(2023, 9, 1, 10),
                }
                for number, name in enumerate(names, start=1)
                for _ in range(2)
            ]
        )

    def test_bulk_report_holds_one_sheet_per_user(self, temp_dir, mocker, capsys):
        df = self._bulk_views("가", "나")
        saves = df.assign(**{cfg.COL_JOB_PERFORMANCE: "저장"})
        mocker.patch(
            "src.checkers.personal_file_checker.load_source",
            return_value=pd.concat([df, saves, saves], ignore_index=True),
        )
        mocker.patch.object(cfg, "VIEW_THRESHOLD", 2)

        result = pfc.run_check("download_dir", temp_dir, "202309")

        assert result.not_run == []
        views = cfg.finding_filename(
            cfg.PERSONAL_INFO_REPORT_BASE,
            cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_VIEWS_SUFFIX,
            "202309",
        )
        sheets = pd.read_excel(
            os.path.join(temp_dir, views), engine="openpyxl", sheet_name=None
        )
        assert list(sheets) == ["E1_가", "E2_나"]
        for name, rows in sheets.items():
            assert rows[cfg.COL_EMPLOYEE_ID].tolist() == [name[:2]] * 2
            assert rows[cfg.COL_JOB_PERFORMANCE].tolist() == ["조회"] * 2
        out = " ".join(capsys.readouterr().out.split())
        assert f"[검출] 조회 2건 이상 (2명) -> 저장 파일: {views}" in out
        assert "[양호] 저장 100건 이상" in out

    def test_bulk_checks_without_a_name_column_do_not_run(self, temp_dir, mocker):
        df = self._bulk_views("가").drop(columns=[cfg.COL_EMPLOYEE_NAME])
        mocker.patch("src.checkers.personal_file_checker.load_source", return_value=df)

        result = pfc.run_check("download_dir", temp_dir, "202309")

        reason = (
            f"'{cfg.COL_EMPLOYEE_NAME}' 컬럼을 찾을 수 없어 작업을 추출할 수 없습니다."
        )
        assert result.not_run == [
            f"조회 1000건 이상: {reason}",
            f"저장 100건 이상: {reason}",
        ]

    def test_failed_bulk_write_leaves_no_workbook(self, temp_dir, mocker):
        # openpyxl rejects control characters in a cell, here on the second sheet.
        df = self._bulk_views("가", "나")
        df.loc[df.index[-1], cfg.COL_DETAIL_CONTENT] = "\x01"
        mocker.patch("src.checkers.personal_file_checker.load_source", return_value=df)
        mocker.patch("src.checkers.personal_file_checker.save_merged_excel")
        mocker.patch.object(cfg, "VIEW_THRESHOLD", 2)

        result = pfc.run_check("download_dir", temp_dir, "202309")

        views = cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_VIEWS_SUFFIX
        assert (cfg.PERSONAL_INFO_REPORT_BASE, views) not in result.outcomes
        assert len(result.not_run) == 1
        assert os.listdir(temp_dir) == []

    def test_forbidden_sheet_characters_are_replaced(self, temp_dir, mocker):
        mocker.patch(
            "src.checkers.personal_file_checker.load_source",
            return_value=self._bulk_views("가", "나/[다]:*?\\'"),
        )
        mocker.patch.object(cfg, "VIEW_THRESHOLD", 2)

        result = pfc.run_check("download_dir", temp_dir, "202309")

        assert result.not_run == []
        path = os.path.join(
            temp_dir,
            cfg.finding_filename(
                cfg.PERSONAL_INFO_REPORT_BASE,
                cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_VIEWS_SUFFIX,
                "202309",
            ),
        )
        wb = openpyxl.load_workbook(path)
        assert wb.sheetnames == ["E1_가", "E2_나__다______"]
        assert [ws.max_row for ws in wb.worksheets] == [3, 3]
        assert {ws["A1"].font.name for ws in wb.worksheets} == {"Pretendard"}
        wb.close()

    def test_self_access_with_float_ids(self, temp_dir, write_source):
        """A blank ID makes pandas read the whole ID column as float."""
        df = pd.DataFrame(
            {
                "교번": [1001, 1002, 1002, None],
                cfg.COL_EMPLOYEE_NAME: ["가", "나", "나", None],
                cfg.COL_PROGRAM_NAME: ["인사마스터"] * 3 + ["기타"],
                cfg.COL_DETAIL_CONTENT: [
                    "sklstfNo=1001",
                    "sklstfNo=1002",
                    "sklstfNo=1001",
                    "",
                ],
                cfg.COL_JOB_PERFORMANCE: ["조회"] * 4,
                cfg.COL_ACCESS_TIME: [pd.Timestamp(2023, 9, 1, 10)] * 4,
            }
        )
        download_dir = write_source(cfg.PERSONAL_INFO_ACCESS_LOG_PREFIX, df)
        save_dir = os.path.join(temp_dir, "out")

        result = pfc.run_check(download_dir, save_dir, "202309")

        assert result.not_run == []
        finding = cfg.finding_filename(
            cfg.PERSONAL_INFO_REPORT_BASE,
            cfg.PERSONAL_INFO_ACCESS_MASTER_SUFFIX,
            "202309",
        )
        rows = pd.read_excel(
            os.path.join(save_dir, finding), engine="openpyxl", dtype=str
        )
        assert rows[cfg.COL_EMPLOYEE_ID].tolist() == ["1002"]
        assert rows[cfg.COL_DETAIL_CONTENT].tolist() == ["sklstfNo=1001"]
