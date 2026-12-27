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


class TestSplitBulkUsers:
    def _records(self, **counts):
        return pd.DataFrame(
            [
                {
                    cfg.COL_EMPLOYEE_ID: employee_id,
                    cfg.COL_EMPLOYEE_NAME: f"이름{employee_id}",
                    cfg.COL_JOB_PERFORMANCE: job,
                }
                for job in ("저장", "조회")
                for employee_id, count in counts.items()
                for _ in range(count)
            ]
        )

    def test_returns_only_the_job_records_of_users_at_the_threshold(self):
        df = self._records(emp2=3, emp1=4, emp3=2)

        found = pfc._split_bulk_users(df, "저장", 3)

        assert [name for name, _ in found] == ["emp1_이름emp1", "emp2_이름emp2"]
        assert [len(records) for _, records in found] == [4, 3]
        for _, records in found:
            assert set(records[cfg.COL_JOB_PERFORMANCE]) == {"저장"}

    def test_below_threshold(self):
        assert pfc._split_bulk_users(self._records(emp1=4), "조회", 5) == []

    @pytest.mark.parametrize(
        "column", [cfg.COL_EMPLOYEE_ID, cfg.COL_EMPLOYEE_NAME, cfg.COL_JOB_PERFORMANCE]
    )
    def test_missing_column(self, column):
        df = self._records(emp1=1).drop(columns=[column])

        with pytest.raises(ValueError, match=column):
            pfc._split_bulk_users(df, "조회", 1)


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
        mocker.patch("src.utils._save_merged_excel")
        mocker.patch.object(cfg, "VIEW_THRESHOLD", 2)

        result = pfc.run_check("download_dir", temp_dir, "202309")

        views = cfg.PERSONAL_INFO_ACCESS_HIGH_VOLUME_VIEWS_SUFFIX
        assert (cfg.PERSONAL_INFO_REPORT_BASE, views) not in result.outcomes
        assert len(result.not_run) == 1
        assert os.listdir(temp_dir) == []

    def test_sheet_names_are_made_valid(self, temp_dir, mocker):
        mocker.patch(
            "src.checkers.personal_file_checker.load_source",
            return_value=self._bulk_views("가", "나/[다]:*?\\'", "긴" * 40),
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
        assert wb.sheetnames == ["E1_가", "E2_나__다______", "E3_" + "긴" * 28]
        assert [ws.max_row for ws in wb.worksheets] == [3, 3, 3]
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


def test_hr_master_matches_only_the_requested_parameter(sample_personal_access_df):
    rows = sample_personal_access_df.iloc[:2].copy()
    rows[cfg.COL_DETAIL_CONTENT] = [
        "prev_sklstfNo=other&sklstfNo=emp1",
        "master?sklstfNo=emp2&sklstfNo=other",
    ]

    findings = pfc._filter_by_job_master_exclude_detail_id(rows)

    assert findings[cfg.COL_EMPLOYEE_ID].tolist() == ["emp2"]


@pytest.mark.parametrize(
    "prefix", ["조회조건:", "a=1&amp;", "조회조건-", "조회.", "조회~"]
)
def test_hr_master_parameter_after_detail_separator(sample_personal_access_df, prefix):
    rows = sample_personal_access_df.head(1).copy()
    rows[cfg.COL_DETAIL_CONTENT] = prefix + "sklstfNo=other"

    findings = pfc._filter_by_job_master_exclude_detail_id(rows)

    assert findings[cfg.COL_EMPLOYEE_ID].tolist() == ["emp1"]


@pytest.mark.parametrize("key", ["prev-sklstfNo", "prev.sklstfNo"])
def test_hr_master_ignores_other_query_keys(sample_personal_access_df, key):
    rows = sample_personal_access_df.head(1).copy()
    rows[cfg.COL_DETAIL_CONTENT] = f"master?{key}=other&sklstfNo=emp1"

    assert pfc._filter_by_job_master_exclude_detail_id(rows).empty
