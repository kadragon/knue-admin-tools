from importlib.metadata import version

from rich.cells import cell_len

import app


def test_banner_shows_installed_version(capsys):
    app.show_banner()

    lines = capsys.readouterr().out.strip().splitlines()
    assert f"초과근무 처리 도구 v{version('overtime-processor')}" in lines[1]
    assert "Overtime Processing Tool" in lines[2]
    assert len({cell_len(line) for line in lines}) == 1
