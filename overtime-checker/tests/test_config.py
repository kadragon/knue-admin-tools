import json
from pathlib import Path

import pytest

import app
from utils.config_utils import load_config


@pytest.fixture
def offered(monkeypatch):
    """Accept every prompt; returns the defaults the user would see."""
    monkeypatch.setattr(app.Prompt, "ask", lambda _, default: default)
    return lambda path: app.get_user_inputs(load_config(str(path)))


DEFAULTS = {
    "DOWNLOAD_DIR": "",
    "WORK_DIR": "",
    "OFFICIAL_DATA_NAMES_STR": "",
}


@pytest.mark.parametrize("content", [None, "{broken", "{}"])
def test_defaults_without_saved_settings(tmp_path, offered, content):
    path = tmp_path / "config.json"
    if content is not None:
        path.write_text(content)

    assert offered(path) == DEFAULTS


def test_saved_settings_replace_only_their_own_defaults(tmp_path, offered):
    path = tmp_path / "config.json"
    # Older versions saved MEAL_FEE, which is no longer a setting.
    path.write_text(json.dumps({"WORK_DIR": "/work", "MEAL_FEE": "7000"}))

    assert offered(path) == {**DEFAULTS, "WORK_DIR": "/work"}


def test_failed_save_keeps_last_settings(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    original = DEFAULTS | {"WORK_DIR": "/previous"}
    app.save_config(original, str(path))

    def interrupted_dump(config, stream, **kwargs):
        stream.write("{")
        raise OSError("disk full")

    monkeypatch.setattr(json, "dump", interrupted_dump)
    with pytest.raises(OSError, match="disk full"):
        app.save_config(DEFAULTS, str(path))

    assert load_config(str(path)) == original
    assert list(tmp_path.iterdir()) == [path]


def test_save_updates_linked_settings_without_replacing_link(tmp_path, monkeypatch):
    settings = tmp_path / "settings"
    settings.mkdir()
    target = settings / "settings.json"
    target.write_text("{}")
    link = tmp_path / "config.json"
    link.symlink_to(target.relative_to(tmp_path))
    changed = DEFAULTS | {"WORK_DIR": "/new"}

    dump = json.dump

    def check_destination(config, stream, **kwargs):
        assert Path(stream.name).parent == settings
        dump(config, stream, **kwargs)

    monkeypatch.setattr(json, "dump", check_destination)
    app.save_config(changed, str(link))

    assert link.is_symlink()
    assert load_config(str(target)) == changed
