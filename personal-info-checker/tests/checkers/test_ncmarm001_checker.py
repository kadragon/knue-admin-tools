"""Tests for ncmarm001_checker: unauthorized permission grant detection."""

import os

import pandas as pd
import pytest

import src.checkers.ncmarm001_checker as nc
from src import config as cfg


class TestLoadAllowlist:
    def test_returns_empty_set_when_env_unset(self, monkeypatch):
        monkeypatch.delenv("NCMARM001_AUTHORIZED_IDS", raising=False)
        assert nc._load_allowlist() == set()

    def test_parses_comma_separated_ids(self, monkeypatch):
        monkeypatch.setenv("NCMARM001_AUTHORIZED_IDS", "10001234,10005678")
        assert nc._load_allowlist() == {"10001234", "10005678"}

    def test_trims_whitespace(self, monkeypatch):
        monkeypatch.setenv("NCMARM001_AUTHORIZED_IDS", " 10001234 , 10005678 ")
        assert nc._load_allowlist() == {"10001234", "10005678"}

    def test_drops_empty_tokens(self, monkeypatch):
        monkeypatch.setenv("NCMARM001_AUTHORIZED_IDS", "10001234,,10005678,")
        assert nc._load_allowlist() == {"10001234", "10005678"}


class TestFilterUnauthorizedGrants:
    def test_raises_when_registrant_id_column_missing(self):
        df = pd.DataFrame({"other_col": ["A"]})
        with pytest.raises(ValueError, match=cfg.COL_REGISTRANT_ID):
            nc._filter_unauthorized_grants(df, {"10001234"})

    def test_returns_rows_not_in_allowlist(self):
        df = pd.DataFrame({cfg.COL_REGISTRANT_ID: ["10001234", "10005678", "10009999"]})
        result = nc._filter_unauthorized_grants(df, {"10001234"})
        assert list(result[cfg.COL_REGISTRANT_ID]) == ["10005678", "10009999"]

    def test_treats_ids_as_strings(self):
        df = pd.DataFrame({cfg.COL_REGISTRANT_ID: [10001234, 10005678]})
        result = nc._filter_unauthorized_grants(df, {"10001234"})
        assert len(result) == 1
        assert str(result[cfg.COL_REGISTRANT_ID].iloc[0]) == "10005678"

    def test_empty_allowlist_returns_all_rows(self):
        df = pd.DataFrame({cfg.COL_REGISTRANT_ID: ["10001234", "10005678"]})
        result = nc._filter_unauthorized_grants(df, set())
        assert len(result) == 2

    def test_normalizes_float_ids_from_excel(self):
        # Excel reads numeric cols with blanks as float; strip trailing .0.
        df = pd.DataFrame({cfg.COL_REGISTRANT_ID: [10001234.0, 10005678.0]})
        result = nc._filter_unauthorized_grants(df, {"10001234"})
        assert len(result) == 1


class TestRunCheck:
    def test_returns_0_when_no_data(self, temp_dir, monkeypatch, mocker):
        monkeypatch.delenv("NCMARM001_AUTHORIZED_IDS", raising=False)
        mocker.patch("src.checkers.ncmarm001_checker.print_checker_header")
        mocker.patch(
            "src.checkers.ncmarm001_checker.find_and_prepare_excel_file",
            return_value=(None, None),
        )

        result = nc.run_check("download_dir", temp_dir, "202603")
        assert result.record_count == 0
        assert result.not_run

    def test_reports_unauthorized_grants(
        self, temp_dir, sample_ncmarm001_df, monkeypatch, mocker
    ):
        monkeypatch.delenv("NCMARM001_AUTHORIZED_IDS", raising=False)
        mocker.patch("src.checkers.ncmarm001_checker.print_checker_header")
        mocker.patch("src.checkers.ncmarm001_checker.print_info")
        mocker.patch(
            "src.checkers.ncmarm001_checker.find_and_prepare_excel_file",
            return_value=(sample_ncmarm001_df, "merged_path"),
        )

        result = nc.run_check("download_dir", temp_dir, "202603")

        assert result.record_count == len(sample_ncmarm001_df)
        suffix = cfg.NCMARM001_UNAUTHORIZED_GRANT_SUFFIX
        assert result.outcomes == {(cfg.NCMARM001_REPORT_BASE, suffix): True}
        finding = cfg.finding_filename(cfg.NCMARM001_REPORT_BASE, suffix, "202603")
        assert finding in os.listdir(temp_dir)
