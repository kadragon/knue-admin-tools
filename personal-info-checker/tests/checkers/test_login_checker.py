import os
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src import config as cfg
from src.checkers import login_checker as lc


class TestFilterIpSwitch:
    def test_filter_ip_switch_multiple_ips(self, sample_login_df):
        # Modify sample to have multiple IPs within window
        df = sample_login_df.copy()
        df.loc[0, "접속일시"] = datetime(2023, 9, 1, 9, 0)
        df.loc[0, "IP"] = "192.168.1.1"
        df.loc[1, "접속일시"] = datetime(2023, 9, 1, 9, 30)  # within 1 hour
        df.loc[1, "IP"] = "192.168.1.2"
        df.loc[2, "접속일시"] = datetime(2023, 9, 1, 9, 45)
        df.loc[2, "IP"] = "192.168.1.3"
        df.loc[2, "교직원ID"] = "emp1"

        result = lc._filter_ip_switch(df)
        assert len(result) == 3  # all flagged

    def test_filter_ip_switch_includes_reason_column(self, sample_login_df):
        df = sample_login_df.copy()
        df.loc[0, "접속일시"] = datetime(2023, 9, 1, 9, 0)
        df.loc[0, "IP"] = "192.168.1.1"
        df.loc[1, "접속일시"] = datetime(2023, 9, 1, 9, 30)
        df.loc[1, "IP"] = "192.168.1.2"
        df.loc[2, "접속일시"] = datetime(2023, 9, 1, 9, 45)
        df.loc[2, "IP"] = "192.168.1.3"
        df.loc[2, "교직원ID"] = "emp1"

        result = lc._filter_ip_switch(df)
        assert cfg.COL_ESTIMATED_REASON in result.columns
        assert (result[cfg.COL_ESTIMATED_REASON] != "").all()

    def test_filter_ip_switch_empty_result_has_reason_column(self, sample_login_df):
        df = sample_login_df.copy()
        df["IP"] = "192.168.1.1"  # All same IP → no flags
        result = lc._filter_ip_switch(df)
        assert result.empty
        assert cfg.COL_ESTIMATED_REASON in result.columns

    def test_filter_ip_switch_no_multiple_ips(self, sample_login_df):
        df = sample_login_df.copy()
        # All same IP
        df["IP"] = "192.168.1.1"

        result = lc._filter_ip_switch(df)
        assert result.empty


class TestFilterIpSwitchFreeze:
    """Golden characterization — freezes detection output (flagged rows AND the
    derived 사유추정/위험도/고유IP수/고유서브넷수 columns) so the vectorized
    rewrite cannot drift. PIPA: detection output must stay bit-identical.

    Threshold = 3 distinct IPs within a 1-hour window (LOGIN_IP_SWITCH_MIN_IPS).
    """

    def _frame(self) -> pd.DataFrame:
        rows = [
            # E1: 3 distinct private /16s within 1h, 20-min gaps -> flagged.
            ("E1", datetime(2026, 5, 1, 9, 0), "192.168.1.1"),
            ("E1", datetime(2026, 5, 1, 9, 20), "10.0.0.1"),
            ("E1", datetime(2026, 5, 1, 9, 40), "172.16.0.1"),
            # E2: 3 logins, all the same IP -> never flagged.
            ("E2", datetime(2026, 5, 1, 10, 0), "192.168.5.5"),
            ("E2", datetime(2026, 5, 1, 10, 20), "192.168.5.5"),
            ("E2", datetime(2026, 5, 1, 10, 40), "192.168.5.5"),
            # E3: only 2 distinct IPs -> below threshold.
            ("E3", datetime(2026, 5, 1, 11, 0), "192.168.9.1"),
            ("E3", datetime(2026, 5, 1, 11, 20), "192.168.9.2"),
        ]
        return pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: [r[0] for r in rows],
                cfg.COL_ACCESS_TIME: [r[1] for r in rows],
                cfg.COL_IP: [r[2] for r in rows],
            }
        )

    def test_frozen_flagged_set(self):
        result = lc._filter_ip_switch(self._frame())
        assert len(result) == 3
        assert set(result[cfg.COL_EMPLOYEE_ID]) == {"E1"}

    def test_frozen_reason_columns(self):
        result = lc._filter_ip_switch(self._frame())
        # all three private /16s, gaps > fast-switch window -> stable classification
        assert (
            list(result[cfg.COL_ESTIMATED_REASON])
            == [cfg.REASON_PRIVATE_CROSS_SUBNET] * 3
        )
        assert list(result[cfg.COL_RISK_LEVEL]) == [cfg.RISK_MEDIUM] * 3
        assert list(result[cfg.COL_UNIQUE_IP_COUNT]) == [3] * 3
        assert list(result[cfg.COL_UNIQUE_SUBNET_COUNT]) == [3] * 3

    def test_nat_timestamps_never_flagged(self):
        # 3 distinct IPs but all timestamps missing -> no real window -> not flagged.
        # Original per-row mask compared NaT and got False -> never flagged.
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["E9"] * 3,
                cfg.COL_ACCESS_TIME: [pd.NaT, pd.NaT, pd.NaT],
                cfg.COL_IP: ["1.1.1.1", "2.2.2.2", "3.3.3.3"],
            }
        )
        assert lc._filter_ip_switch(df).empty

    @pytest.mark.parametrize("seed", range(5))
    def test_flags_the_rows_of_every_dense_window(self, seed):
        """Compare with the definition: any window [t, t + 1h] with 3+ distinct IPs."""
        rng = np.random.default_rng(seed)
        size = 200
        times = pd.Series(
            pd.Timestamp("2026-05-01 09:00")
            + pd.to_timedelta(rng.integers(0, 40, size) * 20, unit="min")
        )
        times[rng.random(size) < 0.05] = pd.NaT
        ips = pd.Series([f"10.0.0.{n}" for n in rng.integers(1, 6, size)], dtype=object)
        ips[rng.random(size) < 0.2] = np.nan
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: [f"E{n}" for n in rng.integers(0, 12, size)],
                cfg.COL_ACCESS_TIME: times,
                cfg.COL_IP: ips,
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
                if window[cfg.COL_IP].nunique() >= 3:
                    expected |= set(window.index)
        assert 0 < len(expected) < size

        result = lc._filter_ip_switch(df)
        assert len(result) == len(expected)
        assert set(result.index) == expected
        keys = list(
            zip(result[cfg.COL_EMPLOYEE_ID], result[cfg.COL_ACCESS_TIME], strict=True)
        )
        assert keys == sorted(keys)


class TestEstimateIpSwitchReason:
    def test_empty_input_has_reason_column(self):
        empty_df = pd.DataFrame(
            columns=[cfg.COL_EMPLOYEE_ID, cfg.COL_ACCESS_TIME, cfg.COL_IP]
        )
        result = lc._estimate_ip_switch_reason(empty_df)
        assert cfg.COL_ESTIMATED_REASON in result.columns
        assert result.empty

    def test_same_24_subnet_classified_as_pc_change(self):
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["192.168.1.10", "192.168.1.20", "192.168.1.30"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        reasons = result[cfg.COL_ESTIMATED_REASON].unique()
        assert len(reasons) == 1
        assert reasons[0] == cfg.REASON_SAME_SUBNET

    def test_same_16_different_24_classified_as_campus_move(self):
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["10.1.1.10", "10.1.2.20", "10.1.3.30"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        reasons = result[cfg.COL_ESTIMATED_REASON].unique()
        assert len(reasons) == 1
        assert reasons[0] == cfg.REASON_CAMPUS_MOVE

    def test_all_private_different_16_classified_as_private_cross_subnet(self):
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["192.168.1.10", "10.0.1.20", "172.16.1.30"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        reasons = result[cfg.COL_ESTIMATED_REASON].unique()
        assert len(reasons) == 1
        assert reasons[0] == cfg.REASON_PRIVATE_CROSS_SUBNET

    def test_private_public_mix_classified_correctly(self):
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["10.0.1.10", "8.8.8.8", "192.168.1.30"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        reasons = result[cfg.COL_ESTIMATED_REASON].unique()
        assert len(reasons) == 1
        assert reasons[0] == cfg.REASON_PRIVATE_PUBLIC_MIX

    def test_all_public_classified_as_public_cross_network(self):
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["8.8.8.8", "1.1.1.1", "203.0.113.5"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        reasons = result[cfg.COL_ESTIMATED_REASON].unique()
        assert len(reasons) == 1
        assert reasons[0] == cfg.REASON_PUBLIC_CROSS_NETWORK

    def test_fast_switch_appends_suffix(self):
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 3),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["192.168.1.10", "192.168.1.20", "192.168.1.30"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        reasons = result[cfg.COL_ESTIMATED_REASON].unique()
        assert len(reasons) == 1
        assert cfg.REASON_FAST_SWITCH_SUFFIX in reasons[0]
        assert cfg.REASON_SAME_SUBNET in reasons[0]

    def test_nan_ip_skipped_no_crash(self):
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["192.168.1.10", float("nan"), "192.168.1.30"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        assert cfg.COL_ESTIMATED_REASON in result.columns
        assert (result[cfg.COL_ESTIMATED_REASON] != "").all()

    def test_malformed_ip_warning_masks_identifiers(self, caplog):
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                ],
                cfg.COL_IP: ["192.0.2.10", "192.0.2"],
            }
        )

        lc._estimate_ip_switch_reason(df)

        assert "malformed IP" in caplog.text
        assert "***" in caplog.text
        assert "192.0.2" not in caplog.text
        assert "emp1" not in caplog.text

    def test_malformed_ip_skipped_no_crash(self):
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["192.168.1.10", "10.1", "192.168.1.30"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        assert cfg.COL_ESTIMATED_REASON in result.columns
        assert (result[cfg.COL_ESTIMATED_REASON] != "").all()

    def test_per_cluster_reason_independent(self):
        """Two separate time clusters for one employee get independent reasons."""
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1"] * 6,
                cfg.COL_ACCESS_TIME: [
                    # Cluster 1: same /24 subnet, 9:00-9:45
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                    datetime(2023, 9, 1, 9, 45),
                    # Cluster 2: different /16, 15:00-15:45 (gap > 1 hour)
                    datetime(2023, 9, 1, 15, 0),
                    datetime(2023, 9, 1, 15, 30),
                    datetime(2023, 9, 1, 15, 45),
                ],
                cfg.COL_IP: [
                    "192.168.1.10",
                    "192.168.1.20",
                    "192.168.1.30",
                    "10.0.1.10",
                    "172.16.1.20",
                    "192.168.1.40",
                ],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        cluster1 = result[result[cfg.COL_ACCESS_TIME] < datetime(2023, 9, 1, 12, 0)]
        cluster2 = result[result[cfg.COL_ACCESS_TIME] > datetime(2023, 9, 1, 12, 0)]
        assert cluster1[cfg.COL_ESTIMATED_REASON].unique()[0] == cfg.REASON_SAME_SUBNET
        assert (
            cluster2[cfg.COL_ESTIMATED_REASON].unique()[0]
            == cfg.REASON_PRIVATE_CROSS_SUBNET
        )

    def test_multi_employee_different_classifications(self):
        """Two employees get independently classified."""
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1", "emp2", "emp2", "emp2"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                    datetime(2023, 9, 1, 9, 45),
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: [
                    "192.168.1.10",
                    "192.168.1.20",
                    "192.168.1.30",
                    "10.0.1.10",
                    "172.16.1.20",
                    "192.168.1.40",
                ],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        emp1 = result[result[cfg.COL_EMPLOYEE_ID] == "emp1"]
        emp2 = result[result[cfg.COL_EMPLOYEE_ID] == "emp2"]
        assert emp1[cfg.COL_ESTIMATED_REASON].unique()[0] == cfg.REASON_SAME_SUBNET
        assert (
            emp2[cfg.COL_ESTIMATED_REASON].unique()[0]
            == cfg.REASON_PRIVATE_CROSS_SUBNET
        )

    def test_same_ip_rapid_logins_no_fast_switch(self):
        """Same IP within 5 min should NOT trigger fast-switch suffix."""
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 2),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["192.168.1.10", "192.168.1.10", "192.168.1.20"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        reason = result[cfg.COL_ESTIMATED_REASON].unique()[0]
        assert cfg.REASON_FAST_SWITCH_SUFFIX not in reason

    def test_fast_switch_not_triggered_above_threshold(self):
        """Different IPs but gap > 5 min should NOT trigger fast-switch suffix."""
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 6),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["192.168.1.10", "192.168.1.20", "192.168.1.30"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        reason = result[cfg.COL_ESTIMATED_REASON].unique()[0]
        assert cfg.REASON_FAST_SWITCH_SUFFIX not in reason


class TestParseIp:
    @pytest.mark.parametrize(
        ("recorded", "address"),
        [
            ("192.168.1.10", "192.168.1.10"),
            (" 192.168.001.010 ", "192.168.1.10"),
            ("::FFFF:192.168.1.10", "192.168.1.10"),
            ("255.255.255.255", "255.255.255.255"),
        ],
    )
    def test_ipv4(self, recorded, address):
        assert str(lc._parse_ip(recorded)) == address

    @pytest.mark.parametrize(
        "recorded",
        ["", "malformed", "10.1", "1.2.3.4.5", "256.1.1.1", "fe80::1", None, 10.1],
    )
    def test_anything_else(self, recorded):
        assert lc._parse_ip(recorded) is None


@pytest.mark.parametrize(
    ("address", "private"),
    [
        ("10.0.0.1", True),
        ("10.255.255.255", True),
        ("172.15.255.255", False),
        ("172.16.0.1", True),
        ("172.31.255.255", True),
        ("172.32.0.1", False),
        ("192.168.0.1", True),
        ("192.168.255.255", True),
        ("192.169.0.1", False),
        ("8.8.8.8", False),
        ("127.0.0.1", False),
        ("203.0.113.1", False),
    ],
)
def test_only_rfc1918_is_private(address, private):
    assert lc._is_private(lc._parse_ip(address)) is private


class TestCalculateRiskLevel:
    def test_same_subnet_low_and_fast_switch_medium(self):
        assert lc._calculate_risk_level(cfg.REASON_SAME_SUBNET, False) == cfg.RISK_LOW
        assert lc._calculate_risk_level(cfg.REASON_SAME_SUBNET, True) == cfg.RISK_MEDIUM

    def test_campus_move_and_private_cross_are_medium(self):
        assert (
            lc._calculate_risk_level(cfg.REASON_CAMPUS_MOVE, False) == cfg.RISK_MEDIUM
        )
        assert (
            lc._calculate_risk_level(cfg.REASON_PRIVATE_CROSS_SUBNET, False)
            == cfg.RISK_MEDIUM
        )

    def test_private_cross_fast_switch_is_high(self):
        assert (
            lc._calculate_risk_level(cfg.REASON_PRIVATE_CROSS_SUBNET, True)
            == cfg.RISK_HIGH
        )

    def test_mixed_and_public_cross_are_high(self):
        assert (
            lc._calculate_risk_level(cfg.REASON_PRIVATE_PUBLIC_MIX, False)
            == cfg.RISK_HIGH
        )
        assert (
            lc._calculate_risk_level(cfg.REASON_PUBLIC_CROSS_NETWORK, False)
            == cfg.RISK_HIGH
        )


class TestRiskAndAnalysisColumns:
    def test_same_24_has_risk_low(self):
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["192.168.1.10", "192.168.1.20", "192.168.1.30"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        assert cfg.COL_RISK_LEVEL in result.columns
        assert (result[cfg.COL_RISK_LEVEL] == cfg.RISK_LOW).all()

    def test_private_cross_fast_switch_risk_high(self):
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 3),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["10.0.1.10", "172.16.1.20", "192.168.1.30"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        assert (result[cfg.COL_RISK_LEVEL] == cfg.RISK_HIGH).all()

    def test_unique_ip_and_subnet_count_columns(self):
        df = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                    datetime(2023, 9, 1, 9, 45),
                ],
                cfg.COL_IP: ["10.1.1.10", "10.1.2.20", "10.1.2.30"],
            }
        )
        result = lc._estimate_ip_switch_reason(df)
        assert cfg.COL_UNIQUE_IP_COUNT in result.columns
        assert cfg.COL_UNIQUE_SUBNET_COUNT in result.columns
        assert (result[cfg.COL_UNIQUE_IP_COUNT] == 3).all()
        assert (result[cfg.COL_UNIQUE_SUBNET_COUNT] == 2).all()

    def test_empty_and_filter_empty_have_new_columns(self):
        empty_df = pd.DataFrame(
            columns=[cfg.COL_EMPLOYEE_ID, cfg.COL_ACCESS_TIME, cfg.COL_IP]
        )
        result = lc._estimate_ip_switch_reason(empty_df)
        for col in [
            cfg.COL_RISK_LEVEL,
            cfg.COL_UNIQUE_IP_COUNT,
            cfg.COL_UNIQUE_SUBNET_COUNT,
        ]:
            assert col in result.columns

        # Also test _filter_ip_switch empty path
        non_flagged = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1", "emp1"],
                cfg.COL_ACCESS_TIME: [
                    datetime(2023, 9, 1, 9, 0),
                    datetime(2023, 9, 1, 9, 30),
                ],
                cfg.COL_IP: ["192.168.1.1", "192.168.1.2"],
            }
        )
        result2 = lc._filter_ip_switch(non_flagged)
        for col in [
            cfg.COL_RISK_LEVEL,
            cfg.COL_UNIQUE_IP_COUNT,
            cfg.COL_UNIQUE_SUBNET_COUNT,
        ]:
            assert col in result2.columns


class TestFilterIpSwitchNaN:
    def test_nan_ip_excluded_from_unique_count(self, sample_login_df):
        """NaN IPs should not count toward the unique IP threshold."""
        df = sample_login_df.copy()
        df.loc[0, "접속일시"] = datetime(2023, 9, 1, 9, 0)
        df.loc[0, "IP"] = "192.168.1.1"
        df.loc[1, "접속일시"] = datetime(2023, 9, 1, 9, 30)
        df.loc[1, "IP"] = "192.168.1.2"
        df.loc[2, "접속일시"] = datetime(2023, 9, 1, 9, 45)
        df.loc[2, "IP"] = float("nan")
        df.loc[2, "교직원ID"] = "emp1"

        result = lc._filter_ip_switch(df)
        # Only 2 real unique IPs (< threshold of 3), should not be flagged
        assert result.empty


class TestMalformedIp:
    """Detection and classification accept the same addresses."""

    @staticmethod
    def _frame(logins: list[tuple[int, object]]) -> pd.DataFrame:
        return pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: ["emp1"] * len(logins),
                cfg.COL_ACCESS_TIME: [datetime(2023, 9, 1, 9, m) for m, _ in logins],
                cfg.COL_IP: [ip for _, ip in logins],
            }
        )

    def test_malformed_ip_does_not_reach_the_threshold(self, capsys):
        df = self._frame([(0, "192.168.1.10"), (20, "10.1"), (45, "192.168.1.30")])

        assert lc._filter_ip_switch(df).empty

        out = capsys.readouterr().out
        assert "1건" in out
        assert "10.1" not in out

    @pytest.mark.parametrize(
        "ip",
        ["192.168.1.999", "192.168.1.x", "192.168.1.-1", "192.168.1.", "2001:db8::1"],
    )
    def test_impossible_address_does_not_count(self, capsys, ip):
        valid = [(0, "192.168.1.10"), (45, "192.168.1.30")]

        assert lc._filter_ip_switch(self._frame([*valid, (20, ip)])).empty

        out = capsys.readouterr().out
        assert "1건" in out
        assert ip not in out

        flagged = lc._filter_ip_switch(
            self._frame([*valid, (20, ip), (30, "192.168.1.20")])
        )
        assert len(flagged) == 4
        assert (flagged[cfg.COL_UNIQUE_IP_COUNT] == 3).all()

    @pytest.mark.parametrize("spelling", ["192.168.001.010", "::ffff:192.168.1.10"])
    def test_two_spellings_are_one_address(self, capsys, spelling):
        same = [(0, "192.168.1.10"), (2, spelling), (45, "192.168.1.30")]

        assert lc._filter_ip_switch(self._frame(same)).empty
        assert "경고" not in capsys.readouterr().out

        flagged = lc._filter_ip_switch(self._frame([*same, (55, "192.168.1.020")]))
        assert (flagged[cfg.COL_UNIQUE_IP_COUNT] == 3).all()
        assert (flagged[cfg.COL_UNIQUE_SUBNET_COUNT] == 1).all()
        assert (flagged[cfg.COL_ESTIMATED_REASON] == cfg.REASON_SAME_SUBNET).all()

    def test_flagged_window_keeps_the_malformed_row(self):
        df = self._frame(
            [
                (0, "192.168.1.10"),
                (20, "10.1"),
                (30, "192.168.1.20"),
                (45, "192.168.1.30"),
            ]
        )

        result = lc._filter_ip_switch(df)

        assert result[cfg.COL_IP].tolist() == df[cfg.COL_IP].tolist()
        assert (result[cfg.COL_UNIQUE_IP_COUNT] == 3).all()

    @pytest.mark.parametrize(
        ("logins", "fast"),
        [
            ([(0, "192.168.1.10"), (2, "10.1"), (30, "192.168.1.20")], False),
            ([(0, "192.168.1.10"), (2, "10.1"), (4, "192.168.1.20")], True),
        ],
    )
    def test_fast_switch_compares_valid_addresses(self, logins, fast):
        result = lc._estimate_ip_switch_reason(self._frame(logins))

        reason = result[cfg.COL_ESTIMATED_REASON].iloc[0]
        assert (cfg.REASON_FAST_SWITCH_SUFFIX in reason) is fast


class TestRunCheck:
    def test_run_check_with_data(self, temp_dir, sample_login_df, mocker):
        mocker.patch("src.checkers.login_checker.print_checker_header")
        mocker.patch(
            "src.checkers.login_checker.load_source",
            return_value=sample_login_df,
        )
        mocker.patch(
            "src.checkers.login_checker._filter_ip_switch", return_value=pd.DataFrame()
        )
        mocker.patch(
            "src.checkers.login_checker.filter_by_time_conditions",
            return_value=pd.DataFrame(),
        )

        save_dir = temp_dir
        result = lc.run_check("download_dir", save_dir, "202309")
        assert result.record_count == len(sample_login_df)
        assert not result.not_run

    def test_run_check_missing_ip_column(self, temp_dir, sample_login_df, mocker):
        mocker.patch("src.checkers.login_checker.print_checker_header")
        mocker.patch(
            "src.checkers.login_checker.load_source",
            return_value=sample_login_df.drop(columns=["IP"]),
        )

        save_dir = temp_dir
        result = lc.run_check("download_dir", save_dir, "202309")

        ip_switch = (cfg.LOGIN_CHECK_REPORT_BASE, cfg.LOGIN_REPORT_IP_SWITCH_SUFFIX)
        assert ip_switch not in result.outcomes
        assert len(result.outcomes) == 2
        assert len(result.not_run) == 1

    def test_ip_report_includes_five_minute_switch_and_one_hour_gap(self, write_source):
        # Two bursts exactly an hour apart share the first burst's fast-switch risk.
        minutes = [0, 5, 20, 80, 95, 110]
        start = pd.Timestamp("2026-05-06 09:00")
        logins = pd.DataFrame(
            {
                cfg.COL_EMPLOYEE_ID: "E1",
                cfg.COL_ACCESS_TIME: start + pd.to_timedelta(minutes, unit="min"),
                cfg.COL_IP: [f"10.0.0.{i}" for i in range(1, 7)],
            }
        )
        directory = write_source(cfg.LOGIN_LOG_FILE_PREFIX, logins)

        lc.run_check(directory, directory, "202605")

        name = cfg.finding_filename(
            cfg.LOGIN_CHECK_REPORT_BASE, cfg.LOGIN_REPORT_IP_SWITCH_SUFFIX, "202605"
        )
        saved = pd.read_excel(Path(directory) / name, engine="openpyxl")
        assert saved[cfg.COL_UNIQUE_IP_COUNT].tolist() == [6] * 6
        assert saved[cfg.COL_RISK_LEVEL].tolist() == [cfg.RISK_MEDIUM] * 6

    def test_run_check_time_filters(self, temp_dir, mocker):
        """업무시간외 covers 23:00-06:59; 휴일 covers weekends and public holidays."""
        times = [
            datetime(2026, 5, 6, 6, 59),  # Wednesday
            datetime(2026, 5, 6, 7, 0),
            datetime(2026, 5, 6, 22, 59),
            datetime(2026, 5, 6, 23, 0),
            datetime(2026, 5, 5, 10, 0),  # Children's Day
            datetime(2026, 5, 9, 10, 0),  # Saturday
        ]
        mocker.patch(
            "src.checkers.login_checker.load_source",
            return_value=pd.DataFrame(
                {
                    cfg.COL_EMPLOYEE_ID: ["E1"] * len(times),
                    cfg.COL_ACCESS_TIME: times,
                    cfg.COL_IP: ["10.0.0.1"] * len(times),
                }
            ),
        )

        lc.run_check("download_dir", temp_dir, "202605")

        for suffix, expected in (
            (cfg.LOGIN_REPORT_OFF_HOURS_SUFFIX, [times[0], times[3]]),
            (cfg.LOGIN_REPORT_HOLIDAY_SUFFIX, [times[4], times[5]]),
        ):
            name = cfg.finding_filename(cfg.LOGIN_CHECK_REPORT_BASE, suffix, "202605")
            saved = pd.read_excel(Path(temp_dir) / name, engine="openpyxl")
            assert list(saved[cfg.COL_ACCESS_TIME]) == expected

    def test_blank_access_time_keeps_holiday_findings(self, temp_dir, mocker):
        mocker.patch(
            "src.checkers.login_checker.load_source",
            return_value=pd.DataFrame(
                {
                    cfg.COL_EMPLOYEE_ID: ["E1", "E2", "E3"],
                    cfg.COL_ACCESS_TIME: [
                        datetime(2026, 5, 5, 10, 0),  # Children's Day
                        pd.NaT,
                        datetime(2026, 5, 6, 10, 0),  # Wednesday
                    ],
                    cfg.COL_IP: ["10.0.0.1"] * 3,
                }
            ),
        )

        result = lc.run_check("download_dir", temp_dir, "202605")

        assert result.not_run == []
        finding = cfg.finding_filename(
            cfg.LOGIN_CHECK_REPORT_BASE, cfg.LOGIN_REPORT_HOLIDAY_SUFFIX, "202605"
        )
        rows = pd.read_excel(os.path.join(temp_dir, finding), engine="openpyxl")
        assert rows[cfg.COL_EMPLOYEE_ID].tolist() == ["E1"]
