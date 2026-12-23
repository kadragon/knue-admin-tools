"""Tests for the per-inspection cache behind load_source."""

import pandas as pd
import pytest

from src import utils


def _patch_source(mocker, *frames):
    find = mocker.patch("src.utils._find_excel_files", return_value=["a.xlsx"])
    mocker.patch("src.utils._merge_and_preprocess_files", side_effect=frames)
    return find


def test_second_load_does_not_read_again(temp_dir, mocker):
    find = _patch_source(mocker, pd.DataFrame({"교직원ID": ["emp1"]}))

    first = utils.load_source(temp_dir, "prefix_", "report")
    second = utils.load_source(temp_dir, "prefix_", "report")

    pd.testing.assert_frame_equal(first, second)
    assert find.call_count == 1


def test_failed_load_is_not_cached(temp_dir, mocker):
    find = _patch_source(mocker, ValueError("bad"), pd.DataFrame({"val": [1]}))

    with pytest.raises(utils.SourceError):
        utils.load_source(temp_dir, "prefix_", "report")

    assert len(utils.load_source(temp_dir, "prefix_", "report")) == 1
    assert find.call_count == 2


def test_returned_frame_is_a_copy(temp_dir, mocker):
    _patch_source(mocker, pd.DataFrame({"val": [1, 2, 3]}))

    first = utils.load_source(temp_dir, "prefix_", "report")
    first["val"] = 99

    result = utils.load_source(temp_dir, "prefix_", "report")
    assert list(result["val"]) == [1, 2, 3]


def test_prefixes_are_cached_independently(temp_dir, mocker):
    _patch_source(mocker, pd.DataFrame({"id": ["A"]}), pd.DataFrame({"id": ["B"]}))

    result_a = utils.load_source(temp_dir, "prefixA_", "report")
    result_b = utils.load_source(temp_dir, "prefixB_", "report")

    assert list(result_a["id"]) == ["A"]
    assert list(result_b["id"]) == ["B"]


def test_clear_causes_next_load_to_read_again(temp_dir, mocker):
    find = _patch_source(mocker, pd.DataFrame(), pd.DataFrame())

    utils.load_source(temp_dir, "prefix_", "report")
    utils.clear_source_cache()
    utils.load_source(temp_dir, "prefix_", "report")

    assert find.call_count == 2
