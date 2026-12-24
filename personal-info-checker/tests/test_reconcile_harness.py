"""Tests for scripts/reconcile-harness.py utility functions."""

import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).parent.parent / "scripts" / "reconcile-harness.py"
_spec = importlib.util.spec_from_file_location("reconcile_harness", _SCRIPT)
_rh = importlib.util.module_from_spec(_spec)  # type: ignore[arg-type]
_spec.loader.exec_module(_rh)  # type: ignore[union-attr]

main = _rh.main


class TestMain:
    def test_done_removes_sprint_with_issue_queue(self, tmp_path, monkeypatch, capsys):
        tasks = tmp_path / "tasks.md"
        changelog = tmp_path / "CHANGELOG.md"
        changelog.write_text("# History\n", encoding="utf-8")
        tasks.write_text(
            "# Example sprint\n\nstatus: done\n\nAcceptance Criteria:\n"
            "- checks pass\n\n- [ ] Follow-up task\n",
            encoding="utf-8",
        )
        monkeypatch.setattr(_rh, "TASKS", tasks)
        monkeypatch.chdir(tmp_path)

        main()

        assert not tasks.exists()
        assert changelog.read_text(encoding="utf-8") == "# History\n"
        output = capsys.readouterr().out
        assert "should close the issue" in output
        assert "Follow-up task" in output

    def test_failed_sprint_leaves_issue_open(self, tmp_path, monkeypatch, capsys):
        tasks = tmp_path / "tasks.md"
        changelog = tmp_path / "CHANGELOG.md"
        tasks.write_text(
            "# Example sprint\n\nstatus: failed\n"
            "Evaluator Feedback: AC #2 not met\n\n- [ ] Follow-up task\n",
            encoding="utf-8",
        )
        changelog.write_text("# History\n", encoding="utf-8")
        monkeypatch.setattr(_rh, "TASKS", tasks)
        monkeypatch.chdir(tmp_path)

        main()

        assert not tasks.exists()
        assert changelog.read_text(encoding="utf-8") == "# History\n"
        output = capsys.readouterr().out
        assert "AC #2 not met" in output
        assert "Follow-up task" in output
        assert "issue remains open" in output

    def test_active_sprint_is_preserved(self, tmp_path, monkeypatch, capsys):
        tasks = tmp_path / "tasks.md"
        tasks.write_text("# Example sprint\n\nstatus: active\n", encoding="utf-8")
        monkeypatch.setattr(_rh, "TASKS", tasks)

        main()

        assert tasks.exists()
        assert "Sprint active" in capsys.readouterr().out
