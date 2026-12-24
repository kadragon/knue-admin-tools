"""
This module performs checks on user login record data.
It identifies suspicious login patterns such as:
- Logins from multiple IP addresses within a short time.
- Logins outside business hours.
- Logins on holidays and weekends.

The main function `login_checker` coordinates these checks and saves the results
to separate Excel files.
"""

import logging
from functools import partial

import numpy as np
import pandas as pd

from .. import config as cfg
from ..config import LoginConfig
from ..display import print_checker_header, print_info
from ..results import CheckerResult
from ..utils import (
    CheckSpec,
    filter_by_time_conditions,
    load_source,
    rows_in_bursts,
    run_pipeline,
    save_merged_excel,
)


def run_check(download_dir: str, save_dir: str, prev_month: str) -> CheckerResult:
    """
    Main function to perform various checks on login record data.

    Reads the login record Excel file and applies the following filters:
    1. IP address changes: Users logging in from multiple IPs within a defined time.
    2. Off-hours access: Logins occurring outside standard business hours.
    3. Holiday/weekend access: Logins occurring on holidays or weekends.

    Each filtered result set is saved to a separate Excel file.

    Parameters:
        download_dir (str): The directory containing the original login
        record Excel files.
        save_dir (str): The directory where the generated report Excel files
        will be saved.
        prev_month (str): The previous month in 'YYYYMM' format, used for
        output file naming.

    Returns:
        CheckerResult: Row count of the original data and the outcome of each
        check.

    Raises:
        SourceError: If the input cannot be loaded or the merged workbook saved.
    """
    print_checker_header(cfg.LOGIN_CHECK_REPORT_BASE)

    config = LoginConfig()
    df = load_source(
        download_dir, cfg.LOGIN_LOG_FILE_PREFIX, cfg.LOGIN_CHECK_REPORT_BASE
    )
    save_merged_excel(df, save_dir, cfg.LOGIN_CHECK_REPORT_BASE, prev_month)

    checks = [
        CheckSpec(
            filter_fn=partial(_filter_ip_switch, config=config),
            suffix=cfg.LOGIN_REPORT_IP_SWITCH_SUFFIX,
            description=(
                f"{config.ip_switch_window_hours}시간 내 "
                f"{config.ip_switch_min_ips}개 이상 IP 사용"
            ),
        ),
        CheckSpec(
            filter_fn=partial(
                filter_by_time_conditions,
                off_hours=(config.off_hours_start, config.off_hours_end),
            ),
            suffix=cfg.LOGIN_REPORT_OFF_HOURS_SUFFIX,
            description="업무 시간 외 로그인",
        ),
        CheckSpec(
            filter_fn=partial(filter_by_time_conditions, days_off=True),
            suffix=cfg.LOGIN_REPORT_HOLIDAY_SUFFIX,
            description="휴일/주말 로그인",
        ),
    ]

    return run_pipeline(df, checks, cfg.LOGIN_CHECK_REPORT_BASE, save_dir, prev_month)


def _split_into_clusters(
    group: pd.DataFrame,
    config: LoginConfig | None = None,
) -> list[pd.DataFrame]:
    """Split a sorted group of rows into time-based clusters.

    Consecutive rows with a gap > ip_switch_window_hours form separate clusters.
    """
    if config is None:
        config = LoginConfig()
    sorted_group = group.sort_values(cfg.COL_ACCESS_TIME)
    clusters: list[pd.DataFrame] = []
    cluster_start = 0
    for i in range(1, len(sorted_group)):
        gap = (
            sorted_group.iloc[i][cfg.COL_ACCESS_TIME]
            - sorted_group.iloc[i - 1][cfg.COL_ACCESS_TIME]
        )
        if gap > pd.Timedelta(hours=config.ip_switch_window_hours):
            clusters.append(sorted_group.iloc[cluster_start:i])
            cluster_start = i
    clusters.append(sorted_group.iloc[cluster_start:])
    return clusters


logger = logging.getLogger(__name__)


def _ip_octets(ip: object) -> list[str] | None:
    """Split an address into its four octets, or None if it is blank or malformed."""
    parts = str(ip).split(".")
    return parts if len(parts) == 4 else None


def _is_private_ip_octets(octets: list[str]) -> bool:
    """Check if parsed IP octets are in RFC 1918 private range."""
    try:
        if len(octets) != 4:
            return False
        nums = [int(o) for o in octets]
        if any(n < 0 or n > 255 for n in nums):
            return False
        first, second = nums[0], nums[1]
    except (ValueError, IndexError):
        return False

    if first == 10:
        return True
    if first == 172 and 16 <= second <= 31:
        return True
    return bool(first == 192 and second == 168)


_RISK_MAP: dict[str, tuple[str, str]] = {
    # reason -> (base_risk, fast_switch_risk)
    cfg.REASON_SAME_SUBNET: (cfg.RISK_LOW, cfg.RISK_MEDIUM),
    cfg.REASON_CAMPUS_MOVE: (cfg.RISK_MEDIUM, cfg.RISK_MEDIUM),
    cfg.REASON_PRIVATE_CROSS_SUBNET: (cfg.RISK_MEDIUM, cfg.RISK_HIGH),
    cfg.REASON_PRIVATE_PUBLIC_MIX: (cfg.RISK_HIGH, cfg.RISK_HIGH),
    cfg.REASON_PUBLIC_CROSS_NETWORK: (cfg.RISK_HIGH, cfg.RISK_HIGH),
}


def _calculate_risk_level(reason: str, has_fast_switch: bool) -> str:
    """Calculate risk level based on reason and fast-switch status."""
    base, fast = _RISK_MAP.get(reason, (cfg.RISK_MEDIUM, cfg.RISK_MEDIUM))
    return fast if has_fast_switch else base


def _estimate_ip_switch_reason(
    df: pd.DataFrame,
    config: LoginConfig | None = None,
) -> pd.DataFrame:
    """Estimate the reason for IP switching patterns per cluster.

    Splits each employee's flagged rows into time-based clusters
    (gap > ip_switch_window_hours), then classifies each cluster:
    - All IPs in same /24 → same network PC change
    - All IPs in same /16 but different /24 → campus move
    - Different /16 → external network access

    Appends a fast-switch suffix if any consecutive different-IP logins
    occur within ip_fast_switch_minutes minutes.

    Blank and malformed IPs (not 4 octets) are skipped during classification.

    Parameters:
        df: DataFrame with COL_EMPLOYEE_ID, COL_ACCESS_TIME, COL_IP columns.
        config: LoginConfig with numeric thresholds. Defaults to LoginConfig().

    Returns:
        DataFrame with added COL_ESTIMATED_REASON column.
    """
    if config is None:
        config = LoginConfig()
    result = df.copy()
    result[cfg.COL_ESTIMATED_REASON] = ""
    result[cfg.COL_RISK_LEVEL] = ""
    result[cfg.COL_UNIQUE_IP_COUNT] = 0
    result[cfg.COL_UNIQUE_SUBNET_COUNT] = 0

    if result.empty:
        return result

    for _emp_id, group in result.groupby(cfg.COL_EMPLOYEE_ID):
        clusters = _split_into_clusters(group, config)

        for cluster in clusters:
            ips = cluster[cfg.COL_IP].dropna().unique()
            octets = []
            for ip in ips:
                parts = _ip_octets(ip)
                if parts is None:
                    logger.warning("Skipping malformed IP '***' for employee '***'")
                    continue
                octets.append(parts)

            if not octets:
                result.loc[cluster.index, cfg.COL_ESTIMATED_REASON] = ""
                continue

            # Classify by subnet
            slash16_set = {(o[0], o[1]) for o in octets}
            slash24_set = {(o[0], o[1], o[2]) for o in octets}

            if len(slash16_set) > 1:
                # Different /16 — classify by private/public status
                all_private = all(_is_private_ip_octets(o) for o in octets)
                any_private = any(_is_private_ip_octets(o) for o in octets)
                if all_private:
                    reason = cfg.REASON_PRIVATE_CROSS_SUBNET
                elif any_private:
                    reason = cfg.REASON_PRIVATE_PUBLIC_MIX
                else:
                    reason = cfg.REASON_PUBLIC_CROSS_NETWORK
            elif len(slash24_set) > 1:
                reason = cfg.REASON_CAMPUS_MOVE
            else:
                reason = cfg.REASON_SAME_SUBNET

            # Check for fast IP switching within the cluster
            # (cluster is already sorted by _split_into_clusters)
            has_fast_switch = False
            has_valid_ip = [_ip_octets(ip) is not None for ip in cluster[cfg.COL_IP]]
            valid = cluster[has_valid_ip]
            for i in range(1, len(valid)):
                prev_row = valid.iloc[i - 1]
                curr_row = valid.iloc[i]
                if prev_row[cfg.COL_IP] != curr_row[cfg.COL_IP]:
                    time_diff = (
                        curr_row[cfg.COL_ACCESS_TIME] - prev_row[cfg.COL_ACCESS_TIME]
                    )
                    if time_diff <= pd.Timedelta(minutes=config.ip_fast_switch_minutes):
                        has_fast_switch = True
                        break

            risk = _calculate_risk_level(reason, has_fast_switch)

            if has_fast_switch:
                reason = f"{reason}{cfg.REASON_FAST_SWITCH_SUFFIX}"

            result.loc[cluster.index, cfg.COL_ESTIMATED_REASON] = reason
            result.loc[cluster.index, cfg.COL_RISK_LEVEL] = risk
            result.loc[cluster.index, cfg.COL_UNIQUE_IP_COUNT] = len(octets)
            result.loc[cluster.index, cfg.COL_UNIQUE_SUBNET_COUNT] = len(slash24_set)

    return result


def _filter_ip_switch(
    df: pd.DataFrame,
    config: LoginConfig | None = None,
) -> pd.DataFrame:
    """
    Filters users who logged in from multiple unique IP addresses within a
    defined time window. Blank and malformed addresses do not count.

    Parameters:
        df (pd.DataFrame): DataFrame containing login records. Expected columns include
                           `COL_ACCESS_TIME` (access timestamp) and
                           `COL_IP` (IP address),
                           and `COL_EMPLOYEE_ID` (employee identifier).
        config: LoginConfig with numeric thresholds. Defaults to LoginConfig().

    Returns:
        pd.DataFrame: DataFrame containing user records that triggered IP change alerts,
                      sorted by employee ID and access time.
                      Returns an empty DataFrame if no such records exist.

    Raises:
        ValueError: If the input DataFrame `df` is None or has no IP column.
    """
    if df is None:
        raise ValueError("Input DataFrame cannot be None.")
    if cfg.COL_IP not in df.columns:
        raise ValueError(f"'{cfg.COL_IP}' 컬럼을 찾을 수 없습니다.")

    if config is None:
        config = LoginConfig()

    ips = df[cfg.COL_IP]
    has_valid_ip = np.array([_ip_octets(ip) is not None for ip in ips], dtype=bool)
    malformed = int(ips.notna().sum() - has_valid_ip.sum())
    if malformed:
        print_info(
            f"경고: 형식이 올바르지 않은 IP {malformed}건은 "
            "IP 변경 검사에서 IP 수에 포함하지 않습니다."
        )

    flagged = rows_in_bursts(
        df.assign(**{cfg.COL_IP: ips.where(has_valid_ip)}),
        np.timedelta64(config.ip_switch_window_hours, "h"),
        config.ip_switch_min_ips,
        distinct_col=cfg.COL_IP,
    )
    # The report shows the addresses as recorded, malformed ones included.
    return _estimate_ip_switch_reason(df.loc[flagged.index], config)
