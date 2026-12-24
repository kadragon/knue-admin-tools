# KNUE Admin Tools

Two independent Python utilities for KNUE administrative work. Each project uses
Python 3.12 and maintains its own `pyproject.toml`, `uv.lock`, and virtual
environment.

| Tool | Working directory | Run from that directory |
| --- | --- | --- |
| [Overtime Checker](overtime-checker/README.md) | `overtime-checker/` | `uv run --locked --python 3.12 src/app.py` |
| [KORUS Personal Info Checker](personal-info-checker/README.md) | `personal-info-checker/` | `uv run --locked korus-checker` |

Run `uv sync --locked --python 3.12` from each project's directory to install
its dependencies. Keep Excel inputs, KORUS logs, HWPX templates, generated reports, and
local settings outside version control. See the tool-specific READMEs for
configuration and input requirements.

## Verification

GitHub Actions runs the overtime tests and the KORUS Ruff, format, mypy,
Bandit, pytest, and harness checks on PRs and pushes to `main`. The overtime Bandit
workflow publishes SARIF on those events and on its weekly schedule.

From the repository root, run the test suites independently:

```sh
(cd overtime-checker && PYTHONPATH=src uv run --locked --python 3.12 pytest)
(cd personal-info-checker && uv run --locked --extra dev pytest)
```

Dependabot checks each project's lockfile separately and watches the shared
GitHub Actions workflows from the repository root.

## Source revisions

- [overtime-checker at `d3c9134`](https://github.com/kadragon/overtime-checker/tree/d3c91348886aa134bc7da21eae0d33e472406ab0)
- [korus-personal-info-checker at `7fc3b7e`](https://github.com/kadragon/korus-personal-info-checker/tree/7fc3b7e080a0eeb6fd9d7ba85f9f0d3635c6e74d)
