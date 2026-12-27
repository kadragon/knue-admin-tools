import os
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src import config as cfg
from src.checkers import download_reason_checker as drc
from src.utils import save_excel_with_autofit


class TestUniqueCharCountBelow5:
    def test_unique_char_count_below_5_true(self):
        assert drc._unique_char_count_below_5("asdfg")
        assert drc._unique_char_count_below_5("12345")

    def test_unique_char_count_below_5_false(self):
        assert not drc._unique_char_count_below_5("research project")
        assert not drc._unique_char_count_below_5("valid reason")


class TestHasKoreanJamo:
    def test_detects_consonants(self):
        assert drc._has_korean_jamo("ㄱㄴㄷ")

    def test_detects_vowels(self):
        assert drc._has_korean_jamo("ㅏㅓㅗ")

    def test_detects_mixed_jamo_and_syllables(self):
        assert drc._has_korean_jamo("ㄹㄹㅇ러ㅏ너덜딘ㅇ")

    def test_normal_korean_not_flagged(self):
        assert not drc._has_korean_jamo("연구 목적으로 필요합니다")

    def test_latin_not_flagged(self):
        assert not drc._has_korean_jamo("research project")

    def test_empty_string_not_flagged(self):
        assert not drc._has_korean_jamo("")


class TestIsLatinGibberish:
    def test_keyboard_mashing_detected(self):
        assert drc._is_latin_gibberish("rodsldfwifdk vjnklavjvecss")

    def test_normal_english_not_flagged(self):
        assert not drc._is_latin_gibberish("research project")

    def test_short_string_skipped(self):
        # Fewer than 8 latin chars — skip check even if consonant-heavy
        assert not drc._is_latin_gibberish("asdfg")

    def test_low_vowel_ratio_detected(self):
        # "bcdfghjk" has 0 vowels → ratio 0.0 < 0.2
        assert drc._is_latin_gibberish("bcdfghjkl")

    def test_consonant_cluster_detected(self):
        # 5 consecutive consonants with otherwise normal vowel ratio
        assert drc._is_latin_gibberish("the strngth of words")


class TestIsSuspiciousReason:
    def test_triggers_via_unique_char_check(self):
        assert drc._is_suspicious_reason("asdfg")

    def test_triggers_via_jamo_check(self):
        assert drc._is_suspicious_reason("ㄹㄹㅇ러ㅏ너덜딘ㅇ")

    def test_triggers_via_latin_gibberish_check(self):
        assert drc._is_suspicious_reason("rodsldfwifdk vjnklavjvecss")

    def test_normal_korean_not_flagged(self):
        assert not drc._is_suspicious_reason("연구 목적으로 필요합니다")

    def test_normal_english_not_flagged(self):
        assert not drc._is_suspicious_reason("research project")

    def test_nan_not_flagged(self):
        assert not drc._is_suspicious_reason(pd.NA)

    def test_none_not_flagged(self):
        assert not drc._is_suspicious_reason(None)

    def test_number_is_read_as_text(self):
        assert drc._is_suspicious_reason(12345)
        assert not drc._is_suspicious_reason(1234567)


class TestCheckDownloadSayu:
    def test_check_download_sayu_invalid_reasons(self, sample_download_df):
        df = sample_download_df.copy()
        df.loc[0, "다운로드사유"] = "asdfg"  # invalid
        df.loc[1, "다운로드사유"] = "research"  # valid

        result = drc._check_download_sayu(df)
        assert len(result) == 1
        assert result.iloc[0]["교직원ID"] == "emp1"

    def test_check_download_sayu_missing_column(self, sample_download_df):
        df = sample_download_df.drop(columns=["다운로드사유"])

        with pytest.raises(ValueError):
            drc._check_download_sayu(df)

    def test_check_download_sayu_catches_jamo_gibberish(self, sample_download_df):
        df = sample_download_df.copy()
        df.loc[0, "다운로드사유"] = "ㄹㄹㅇ러ㅏ너덜딘ㅇ"  # jamo mashing
        df.loc[1, "다운로드사유"] = "연구 목적으로 필요합니다"  # valid

        result = drc._check_download_sayu(df)
        assert len(result) == 1
        assert result.iloc[0]["교직원ID"] == "emp1"

    def test_check_download_sayu_catches_latin_gibberish(self, sample_download_df):
        df = sample_download_df.copy()
        df.loc[0, "다운로드사유"] = "rodsldfwifdk vjnklavjvecss"  # latin mashing
        df.loc[1, "다운로드사유"] = "연구 목적으로 필요합니다"  # valid

        result = drc._check_download_sayu(df)
        assert len(result) == 1
        assert result.iloc[0]["교직원ID"] == "emp1"

    def test_check_download_sayu_multiple_suspicious(self, sample_download_df):
        df = sample_download_df.copy()
        df.loc[0, "다운로드사유"] = "ㄹㄹㅇ러ㅏ너덜딘ㅇ"  # jamo
        df.loc[1, "다운로드사유"] = "rodsldfwifdk vjnklavjvecss"  # latin gibberish

        result = drc._check_download_sayu(df)
        assert len(result) == 2


def test_download_labels():
    assert cfg.DOWNLOAD_REASON_HIGH_DOWNLOAD_COUNT_SUFFIX == "100건 이상"
    assert cfg.DOWNLOAD_REASON_HIGH_FREQUENCY_SUFFIX == "1시간20건이상"


class TestFilterHighDownloadUsers:
    @pytest.mark.parametrize(("count", "expected_rows"), [(99, 0), (100, 1)])
    def test_download_count_boundary(self, sample_download_df, count, expected_rows):
        df = sample_download_df.iloc[:1].copy()
        df[cfg.COL_DOWNLOAD_COUNT] = count

        assert len(drc._filter_high_download_users(df)) == expected_rows

    def test_filter_high_download_users_above_threshold(self, sample_download_df):
        df = sample_download_df.copy()
        df["다운로드데이터수(건)"] = 50
        df.loc[0, "다운로드데이터수(건)"] = 150  # above 100

        result = drc._filter_high_download_users(df)
        assert len(result) == 1

    def test_filter_high_download_users_below_threshold(self, sample_download_df):
        df = sample_download_df.copy()
        df["다운로드데이터수(건)"] = 50  # below

        result = drc._filter_high_download_users(df)
        assert result.empty

    def test_filter_high_download_users_missing_column(self, sample_download_df):
        df = sample_download_df.drop(columns=["다운로드데이터수(건)"])

        with pytest.raises(ValueError):
            drc._filter_high_download_users(df)


class TestFilterHighFreqDownload:
    def test_filter_high_freq_download_high_freq(self, sample_download_df):
        df = sample_download_df.copy()
        # Add multiple downloads within 1 hour
        for i in range(20):
            new_row = df.iloc[0].copy()
            new_row["접속일시"] = datetime(2023, 9, 1, 10, i)
            df = pd.concat([df, pd.DataFrame([new_row])], ignore_index=True)

        result = drc._filter_high_freq_download(df)
        assert len(result) > 0

    def test_filter_high_freq_download_low_freq(self, sample_download_df):
        result = drc._filter_high_freq_download(sample_download_df)
        assert result.empty


class TestFilterHighFreqDownloadFreeze:
    """Golden characterization — freezes detection output so the vectorized
    rewrite cannot drift (PIPA: flagged row-set must stay bit-identical).

    Threshold = 20 downloads within a 1-hour window (DOWNLOAD_FREQUENCY_THRESHOLD).
    """

    def _frame(self) -> pd.DataFrame:
        rows = []
        # E1: exactly 20 downloads inside one hour -> the whole burst flags.
        for i in range(20):
            rows.append(("E1", datetime(2026, 5, 1, 9, i)))
        # E2: 19 downloads inside one hour -> below threshold, never flagged.
        for i in range(19):
            rows.append(("E2", datetime(2026, 5, 1, 11, i)))
        # E3: 3 downloads spread across days -> never in a dense window.
        for d in range(3):
            rows.append(("E3", datetime(2026, 5, 1 + d, 14, 0)))
        return pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: [r[0] for r in rows],
                cfg.COL_ACCESS_TIME: [r[1] for r in rows],
                cfg.COL_DOWNLOAD_REASON: ["x"] * len(rows),
                cfg.COL_DOWNLOAD_COUNT: [1] * len(rows),
            }
        )

    def test_frozen_flagged_set(self):
        result = drc._filter_high_freq_download(self._frame())
        # Exactly E1's 20-row burst, nothing else.
        assert len(result) == 20
        assert set(result[cfg.COL_EMPLOYEE_ID]) == {"E1"}
        # Sorted by (employee, time) — first row is the burst start.
        assert result.iloc[0][cfg.COL_ACCESS_TIME] == datetime(2026, 5, 1, 9, 0)

    def test_threshold_boundary_excludes_19(self):
        result = drc._filter_high_freq_download(self._frame())
        assert "E2" not in set(result[cfg.COL_EMPLOYEE_ID])
        assert "E3" not in set(result[cfg.COL_EMPLOYEE_ID])

    def test_nat_timestamps_never_flagged(self):
        # 25 rows with missing 접속일시 must not form a synthetic window.
        # Original per-row mask compared NaT and got False -> never flagged.
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["E9"] * 25,
                cfg.COL_ACCESS_TIME: [pd.NaT] * 25,
                cfg.COL_DOWNLOAD_REASON: ["x"] * 25,
                cfg.COL_DOWNLOAD_COUNT: [1] * 25,
            }
        )
        assert drc._filter_high_freq_download(df).empty

    @pytest.mark.parametrize("seed", range(5))
    def test_flags_the_rows_of_every_dense_window(self, seed):
        """Compare with the definition: any window [t, t + 1h] with 20+ rows."""
        rng = np.random.default_rng(seed)
        size = 400
        times = pd.Series(
            pd.Timestamp("2026-05-01 09:00")
            + pd.to_timedelta(rng.integers(0, 24, size) * 20, unit="min")
        )
        times[rng.random(size) < 0.05] = pd.NaT
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: [f"E{n}" for n in rng.integers(0, 5, size)],
                cfg.COL_ACCESS_TIME: times,
            }
        )
        df.index = pd.Index(rng.permutation(size))

        expected = set()
        for _, group in df.groupby(cfg.COL_EMPLOYEE_ID):
            for start in group[cfg.COL_ACCESS_TIME]:
                window = group[
                    group[cfg.COL_ACCESS_TIME].between(
                        start, start + pd.Timedelta(hours=1)
                    )
                ]
                if len(window) >= 20:
                    expected |= set(window.index)
        assert 0 < len(expected) < size

        result = drc._filter_high_freq_download(df)
        assert len(result) == len(expected)
        assert set(result.index) == expected
        keys = list(
            zip(result[cfg.COL_EMPLOYEE_ID], result[cfg.COL_ACCESS_TIME], strict=True)
        )
        assert keys == sorted(keys)


class TestRunCheck:
    def test_run_check_with_data(self, temp_dir, sample_download_df, mocker):
        mocker.patch("src.checkers.download_reason_checker.print_checker_header")
        mocker.patch(
            "src.checkers.download_reason_checker.load_source",
            return_value=sample_download_df,
        )
        mocker.patch(
            "src.checkers.download_reason_checker._load_access_logs",
            return_value=None,
        )
        mocker.patch("src.checkers.download_reason_checker.print_info")
        mocker.patch(
            "src.checkers.download_reason_checker._check_download_sayu",
            return_value=pd.DataFrame(),
        )
        mocker.patch(
            "src.checkers.download_reason_checker._filter_high_download_users",
            return_value=pd.DataFrame(),
        )
        mocker.patch(
            "src.checkers.download_reason_checker._filter_high_freq_download",
            return_value=pd.DataFrame(),
        )
        mocker.patch(
            "src.checkers.download_reason_checker.filter_by_time_conditions",
            return_value=pd.DataFrame(),
        )

        save_dir = temp_dir
        result = drc.run_check("download_dir", save_dir, "202309")
        assert result.record_count == len(sample_download_df)
        assert not result.not_run

    @pytest.mark.parametrize(
        ("access_time", "expected"),
        [
            (datetime(2023, 9, 1, 9, 58), "[5분이내] 인사조회"),
            (datetime(2023, 9, 1, 10, 2), ""),
        ],
    )
    def test_run_check_with_access_logs_enriches(
        self, temp_dir, sample_download_df, mocker, access_time, expected
    ):
        access_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1"],
                cfg.COL_ACCESS_TIME: [access_time],
                cfg.COL_PROGRAM_NAME: ["인사조회"],
                cfg.COL_JOB_PERFORMANCE: ["조회"],
            }
        )
        mocker.patch("src.checkers.download_reason_checker.print_checker_header")
        mocker.patch("src.checkers.download_reason_checker.print_info")
        mocker.patch(
            "src.checkers.download_reason_checker.load_source",
            return_value=sample_download_df,
        )
        mocker.patch(
            "src.checkers.download_reason_checker._load_access_logs",
            return_value=access_df,
        )

        result = drc.run_check("download_dir", temp_dir, "202309")

        assert result.record_count == len(sample_download_df)
        assert not result.not_run
        path = Path(temp_dir) / f"{cfg.DOWNLOAD_REASON_REPORT_BASE}_202309.xlsx"
        saved = pd.read_excel(path, engine="openpyxl", keep_default_na=False)
        assert saved.loc[0, cfg.COL_ACCESS_LOG_SUMMARY] == expected

    def test_run_check_without_access_logs_graceful(
        self, temp_dir, sample_download_df, mocker
    ):
        mocker.patch("src.checkers.download_reason_checker.print_checker_header")
        mock_print_info = mocker.patch(
            "src.checkers.download_reason_checker.print_info"
        )
        mocker.patch(
            "src.checkers.download_reason_checker.load_source",
            return_value=sample_download_df,
        )
        mocker.patch(
            "src.checkers.download_reason_checker._load_access_logs",
            return_value=None,
        )

        result = drc.run_check("download_dir", temp_dir, "202309")
        assert result.record_count == len(sample_download_df)
        assert not result.not_run
        # Should have logged a warning about missing access logs
        warning_calls = [
            c for c in mock_print_info.call_args_list if "접속기록" in str(c)
        ]
        assert len(warning_calls) > 0

    def test_run_check_time_filter(self, temp_dir, mocker):
        """업무시간외 covers 23:00-07:59, weekends and public holidays."""
        times = [
            datetime(2026, 5, 5, 10, 0),  # Children's Day
            datetime(2026, 5, 6, 7, 59),  # Wednesday
            datetime(2026, 5, 6, 8, 0),
            datetime(2026, 5, 6, 22, 59),
            datetime(2026, 5, 6, 23, 0),
            datetime(2026, 5, 9, 10, 0),  # Saturday
        ]
        mocker.patch(
            "src.checkers.download_reason_checker.load_source",
            return_value=pd.DataFrame(
                {
                    cfg.COL_EMPLOYEE_ID: ["E1"] * len(times),
                    cfg.COL_ACCESS_TIME: times,
                    cfg.COL_DOWNLOAD_REASON: ["연구 자료 분석용"] * len(times),
                    cfg.COL_DOWNLOAD_COUNT: [1] * len(times),
                }
            ),
        )
        mocker.patch(
            "src.checkers.download_reason_checker._load_access_logs",
            return_value=None,
        )

        drc.run_check("download_dir", temp_dir, "202605")

        name = cfg.finding_filename(
            cfg.DOWNLOAD_REASON_REPORT_BASE,
            cfg.DOWNLOAD_REASON_OFF_HOURS_SUFFIX,
            "202605",
        )
        saved = pd.read_excel(Path(temp_dir) / name, engine="openpyxl")
        assert list(saved[cfg.COL_ACCESS_TIME]) == [
            times[0],
            times[1],
            times[4],
            times[5],
        ]


class TestEnrichWithAccessLogSummary:
    def test_empty_access_log_preserves_original(self, sample_download_df):
        access_df = pd.DataFrame(
            columns=[
                cfg.COL_EMPLOYEE_ID,
                cfg.COL_ACCESS_TIME,
                cfg.COL_PROGRAM_NAME,
                cfg.COL_JOB_PERFORMANCE,
            ]
        )
        result = drc._enrich_with_access_log_summary(sample_download_df, access_df)
        assert len(result) == len(sample_download_df)
        assert cfg.COL_ACCESS_LOG_SUMMARY in result.columns
        assert "최근접속기록거리(분)" not in result.columns
        assert all(result[cfg.COL_ACCESS_LOG_SUMMARY] == "")

    def test_before_window_match_produces_summary_with_prefix(self, sample_download_df):
        # emp1 downloads at 10:00, access at 9:58 (2min before) -> [5분이내]
        access_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1"],
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 9, 58)],
                cfg.COL_PROGRAM_NAME: ["인사조회"],
                cfg.COL_JOB_PERFORMANCE: ["조회"],
            }
        )
        result = drc._enrich_with_access_log_summary(sample_download_df, access_df)
        summary = result.loc[
            result[cfg.COL_EMPLOYEE_ID] == "emp1", cfg.COL_ACCESS_LOG_SUMMARY
        ].iloc[0]
        assert summary == "[5분이내] 인사조회"

    def test_after_download_time_no_match(self, sample_download_df):
        # emp1 downloads at 10:00, access at 10:02 (after) -> no match
        access_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1"],
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 10, 2)],
                cfg.COL_PROGRAM_NAME: ["인사조회"],
                cfg.COL_JOB_PERFORMANCE: ["조회"],
            }
        )
        result = drc._enrich_with_access_log_summary(sample_download_df, access_df)
        summary = result.loc[
            result[cfg.COL_EMPLOYEE_ID] == "emp1", cfg.COL_ACCESS_LOG_SUMMARY
        ].iloc[0]
        assert summary == ""

    def test_expands_to_10min_window(self, sample_download_df):
        # emp1 downloads at 10:00, access at 9:52 (8min before)
        # Not in 5min, but in 10min -> [10분이내]
        access_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1"],
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 9, 52)],
                cfg.COL_PROGRAM_NAME: ["인사조회"],
                cfg.COL_JOB_PERFORMANCE: ["조회"],
            }
        )
        result = drc._enrich_with_access_log_summary(sample_download_df, access_df)
        summary = result.loc[
            result[cfg.COL_EMPLOYEE_ID] == "emp1", cfg.COL_ACCESS_LOG_SUMMARY
        ].iloc[0]
        assert summary == "[10분이내] 인사조회"

    def test_expands_to_15min_window(self, sample_download_df):
        # emp1 downloads at 10:00, access at 9:48 (12min before)
        # Not in 5 or 10min, but in 15min -> [15분이내]
        access_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1"],
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 9, 48)],
                cfg.COL_PROGRAM_NAME: ["인사조회"],
                cfg.COL_JOB_PERFORMANCE: ["조회"],
            }
        )
        result = drc._enrich_with_access_log_summary(sample_download_df, access_df)
        summary = result.loc[
            result[cfg.COL_EMPLOYEE_ID] == "emp1", cfg.COL_ACCESS_LOG_SUMMARY
        ].iloc[0]
        assert summary == "[15분이내] 인사조회"

    def test_beyond_15min_no_match(self, sample_download_df):
        # emp1 downloads at 10:00, access at 9:44 (16min before) -> no match
        access_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1"],
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 9, 44)],
                cfg.COL_PROGRAM_NAME: ["인사조회"],
                cfg.COL_JOB_PERFORMANCE: ["조회"],
            }
        )
        result = drc._enrich_with_access_log_summary(sample_download_df, access_df)
        summary = result.loc[
            result[cfg.COL_EMPLOYEE_ID] == "emp1", cfg.COL_ACCESS_LOG_SUMMARY
        ].iloc[0]
        assert summary == ""

    def test_different_employee_no_match(self, sample_download_df):
        access_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp999"],
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 10, 2)],
                cfg.COL_PROGRAM_NAME: ["인사조회"],
                cfg.COL_JOB_PERFORMANCE: ["조회"],
            }
        )
        result = drc._enrich_with_access_log_summary(sample_download_df, access_df)
        assert all(result[cfg.COL_ACCESS_LOG_SUMMARY] == "")

    def test_duplicate_program_shows_xN(self, sample_download_df):
        # emp1 downloads at 10:00, accesses at 9:57, 9:58, 9:59 (before)
        access_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 57),
                    datetime(2023, 9, 1, 9, 58),
                    datetime(2023, 9, 1, 9, 59),
                ],
                cfg.COL_PROGRAM_NAME: ["인사조회", "인사조회", "급여조회"],
                cfg.COL_JOB_PERFORMANCE: ["조회", "조회", "조회"],
            }
        )
        result = drc._enrich_with_access_log_summary(sample_download_df, access_df)
        summary = result.loc[
            result[cfg.COL_EMPLOYEE_ID] == "emp1", cfg.COL_ACCESS_LOG_SUMMARY
        ].iloc[0]
        assert "[5분이내]" in summary
        assert "인사조회 x2" in summary
        assert "급여조회" in summary

    def test_no_detail_column_still_works(self):
        download_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1"],
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 10, 0)],
                cfg.COL_DOWNLOAD_REASON: ["연구"],
                cfg.COL_DOWNLOAD_COUNT: [10],
            }
        )
        # Access at 9:58 (before download)
        access_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1"],
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 9, 58)],
                cfg.COL_PROGRAM_NAME: ["인사조회"],
                cfg.COL_JOB_PERFORMANCE: ["조회"],
            }
        )
        result = drc._enrich_with_access_log_summary(download_df, access_df)
        summary = result[cfg.COL_ACCESS_LOG_SUMMARY].iloc[0]
        assert summary == "[5분이내] 인사조회"

    def test_dtype_mismatch_int_vs_str(self):
        download_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: [12345],
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 10, 0)],
                cfg.COL_DOWNLOAD_REASON: ["연구"],
                cfg.COL_DOWNLOAD_COUNT: [10],
            }
        )
        access_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["12345"],
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 9, 58)],
                cfg.COL_PROGRAM_NAME: ["인사조회"],
                cfg.COL_JOB_PERFORMANCE: ["조회"],
            }
        )
        result = drc._enrich_with_access_log_summary(download_df, access_df)
        summary = result[cfg.COL_ACCESS_LOG_SUMMARY].iloc[0]
        assert summary == "[5분이내] 인사조회"

    def test_missing_required_columns_graceful(self):
        download_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1"],
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 10, 0)],
                cfg.COL_DOWNLOAD_REASON: ["연구"],
                cfg.COL_DOWNLOAD_COUNT: [10],
            }
        )
        access_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1"],
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 10, 2)],
            }
        )
        result = drc._enrich_with_access_log_summary(download_df, access_df)
        assert len(result) == len(download_df)
        assert cfg.COL_ACCESS_LOG_SUMMARY in result.columns
        assert all(result[cfg.COL_ACCESS_LOG_SUMMARY] == "")


class TestLoadAccessLogs:
    def test_returns_none_when_source_unavailable(self, temp_dir):
        assert drc._load_access_logs(temp_dir) is None

    def test_happy_path_returns_deduplicated_df(self, temp_dir, mocker):
        raw_df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 10, 0),
                    datetime(2023, 9, 1, 10, 0),
                ],
                cfg.COL_PROGRAM_NAME: ["인사조회", "인사조회"],
                cfg.COL_JOB_PERFORMANCE: ["조회", "조회"],
            }
        )
        mocker.patch(
            "src.checkers.download_reason_checker.load_source",
            return_value=raw_df,
        )
        result = drc._load_access_logs(temp_dir)
        assert result is not None
        assert len(result) == 1


class TestRunCheckErrorIsolation:
    def test_enrichment_error_does_not_crash_checks(
        self, temp_dir, sample_download_df, mocker
    ):
        mocker.patch("src.checkers.download_reason_checker.print_checker_header")
        mock_info = mocker.patch("src.checkers.download_reason_checker.print_info")
        mocker.patch(
            "src.checkers.download_reason_checker.load_source",
            return_value=sample_download_df,
        )
        mocker.patch(
            "src.checkers.download_reason_checker._load_access_logs",
            return_value=pd.DataFrame({"dummy": [1]}),
        )
        mocker.patch(
            "src.checkers.download_reason_checker._enrich_with_access_log_summary",
            side_effect=KeyError("missing column"),
        )

        result = drc.run_check("download_dir", temp_dir, "202309")

        assert result.record_count == len(sample_download_df)
        assert not result.not_run
        assert len(result.outcomes) == 4
        assert any("오류 발생" in str(c) for c in mock_info.call_args_list)


def test_unparseable_access_log_skips_only_the_cross_check(
    tmp_path, sample_download_df, sample_personal_access_df
):
    month = f"{datetime.today():%Y%m}"
    sample_download_df.to_excel(
        tmp_path / f"{cfg.PERSONAL_INFO_DOWNLOAD_REASON_PREFIX}{month}.xlsx",
        index=False,
    )
    sample_personal_access_df.assign(접속일시="not a date").to_excel(
        tmp_path / f"{cfg.PERSONAL_INFO_ACCESS_LOG_PREFIX}{month}.xlsx", index=False
    )

    result = drc.run_check(str(tmp_path), str(tmp_path), "202309")

    assert len(result.outcomes) == 4
    assert not result.not_run


def test_blank_access_time_keeps_holiday_findings(temp_dir, mocker):
    mocker.patch(
        "src.checkers.download_reason_checker.load_source",
        return_value=pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["E1", "E2", "E3"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2026, 5, 5, 10, 0),  # Children's Day
                    pd.NaT,
                    datetime(2026, 5, 6, 10, 0),  # Wednesday
                ],
                cfg.COL_DOWNLOAD_REASON: ["업무 처리용 자료"] * 3,
                cfg.COL_DOWNLOAD_COUNT: [1] * 3,
            }
        ),
    )
    mocker.patch(
        "src.checkers.download_reason_checker._load_access_logs", return_value=None
    )

    result = drc.run_check("download_dir", temp_dir, "202605")

    assert result.not_run == []
    finding = cfg.finding_filename(
        cfg.DOWNLOAD_REASON_REPORT_BASE, cfg.DOWNLOAD_REASON_OFF_HOURS_SUFFIX, "202605"
    )
    rows = pd.read_excel(os.path.join(temp_dir, finding), engine="openpyxl")
    assert rows[cfg.COL_EMPLOYEE_ID].tolist() == ["E1"]


def test_export_without_rows_finds_nothing(write_source, sample_download_df):
    directory = write_source(
        cfg.PERSONAL_INFO_DOWNLOAD_REASON_PREFIX, sample_download_df.iloc[:0]
    )

    result = drc.run_check(directory, directory, "202309")

    assert result.not_run == []
    assert list(result.outcomes.values()) == [False] * 4


def test_preserve_numeric_reason(tmp_path, sample_download_df):
    source = f"{cfg.PERSONAL_INFO_DOWNLOAD_REASON_PREFIX}{datetime.today():%Y%m}.xlsx"
    df = sample_download_df.head(2).copy()
    df[cfg.COL_DOWNLOAD_REASON] = ["12345", None]
    df.to_excel(tmp_path / source, index=False)

    result = drc.run_check(str(tmp_path), str(tmp_path), "202309")

    finding = (
        cfg.DOWNLOAD_REASON_REPORT_BASE,
        cfg.DOWNLOAD_REASON_INVALID_REASON_SUFFIX,
    )
    assert result.outcomes[finding]
    path = tmp_path / cfg.finding_filename(*finding, "202309")
    rows = pd.read_excel(path, engine="openpyxl", dtype=str)
    assert rows[cfg.COL_DOWNLOAD_REASON].tolist() == ["12345"]


@pytest.mark.parametrize("reason", ["N/A", "NA", "NULL", "#N/A"])
def test_preserve_literal_download_reasons(tmp_path, sample_download_df, reason):
    source = f"{cfg.PERSONAL_INFO_DOWNLOAD_REASON_PREFIX}{datetime.today():%Y%m}.xlsx"
    sample_download_df[cfg.COL_DOWNLOAD_REASON] = [reason, None]
    sample_download_df[cfg.COL_DOWNLOAD_COUNT] = [1, "N/A"]
    # Use the report writer to store even Excel error tokens as literal text.
    save_excel_with_autofit(sample_download_df, str(tmp_path / source))

    result = drc.run_check(str(tmp_path), str(tmp_path), "202309")

    base = cfg.DOWNLOAD_REASON_REPORT_BASE
    suffix = cfg.DOWNLOAD_REASON_INVALID_REASON_SUFFIX
    assert result.outcomes[base, suffix]
    assert not result.not_run
    merged = pd.read_excel(
        tmp_path / f"{base}_202309.xlsx", engine="openpyxl", keep_default_na=False
    )
    assert merged[cfg.COL_DOWNLOAD_REASON].tolist() == [reason, ""]
    assert merged[cfg.COL_DOWNLOAD_COUNT].tolist() == [1, ""]
    path = tmp_path / cfg.finding_filename(base, suffix, "202309")
    rows = pd.read_excel(path, engine="openpyxl", keep_default_na=False)
    assert rows[cfg.COL_DOWNLOAD_REASON].tolist() == [reason]


def test_grouped_download_counts_keep_other_users_totals(
    write_source, sample_download_df
):
    sample_download_df = sample_download_df.iloc[[0, 1, 1, 1]].copy()
    sample_download_df[cfg.COL_EMPLOYEE_ID] = ["emp1", "emp2", "emp2", "emp3"]
    sample_download_df[cfg.COL_DOWNLOAD_COUNT] = ["1,000", 40, 60, 2]
    directory = write_source(
        cfg.PERSONAL_INFO_DOWNLOAD_REASON_PREFIX, sample_download_df
    )

    result = drc.run_check(directory, directory, "202309")

    base = cfg.DOWNLOAD_REASON_REPORT_BASE
    suffix = cfg.DOWNLOAD_REASON_HIGH_DOWNLOAD_COUNT_SUFFIX
    assert not result.not_run
    assert result.outcomes[base, suffix]
    path = os.path.join(directory, cfg.finding_filename(base, suffix, "202309"))
    rows = pd.read_excel(path, engine="openpyxl")
    assert rows[cfg.COL_EMPLOYEE_ID].tolist() == ["emp1", "emp2", "emp2"]


def test_blank_id_does_not_inherit_literal_nan_access(
    write_source, sample_download_df, sample_personal_access_df
):
    access = sample_personal_access_df.head(1).copy()
    access[cfg.COL_EMPLOYEE_ID] = "nan"
    write_source(cfg.PERSONAL_INFO_ACCESS_LOG_PREFIX, access)
    sample_download_df[cfg.COL_EMPLOYEE_ID] = [None, "nan"]
    sample_download_df[cfg.COL_ACCESS_TIME] = datetime(2023, 9, 1, 10, 1)
    directory = write_source(
        cfg.PERSONAL_INFO_DOWNLOAD_REASON_PREFIX, sample_download_df
    )

    drc.run_check(directory, directory, "202309")

    merged = Path(directory) / f"{cfg.DOWNLOAD_REASON_REPORT_BASE}_202309.xlsx"
    rows = pd.read_excel(merged, engine="openpyxl", keep_default_na=False)
    assert rows.at[0, cfg.COL_ACCESS_LOG_SUMMARY] == ""
    assert rows.at[1, cfg.COL_ACCESS_LOG_SUMMARY] == "[5분이내] 인사마스터"
