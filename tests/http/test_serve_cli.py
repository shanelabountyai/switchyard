"""``switchyard serve`` on the command line: exit 2 on any other host, a bad file or an existing ledger."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from switchyard.cli import app
from switchyard.server.serve import BANNER
from tests.http.test_serve import CATALOG, POLICY, TEAMS

runner = CliRunner()


def _args(data_dir: Path, *extra: str) -> list[str]:
    return [
        "serve",
        "--catalog",
        str(CATALOG),
        "--policy",
        str(POLICY),
        "--teams",
        str(TEAMS),
        "--data-dir",
        str(data_dir),
        *extra,
    ]


def test_other_host_exits_2_and_prints_the_banner_first(tmp_path: Path) -> None:
    result = runner.invoke(app, _args(tmp_path / "d", "--host", "0.0.0.0"))
    assert result.exit_code == 2
    assert result.output.splitlines()[0] == BANNER
    assert not (tmp_path / "d").exists()


def test_existing_ledger_exits_2(tmp_path: Path) -> None:
    (tmp_path / "ledger.jsonl").write_text("x\n")
    result = runner.invoke(app, _args(tmp_path))
    assert result.exit_code == 2
    assert "already exists" in result.output


def test_bad_file_exits_2(tmp_path: Path) -> None:
    args = _args(tmp_path / "d")
    args[args.index("--teams") + 1] = str(tmp_path / "missing.yaml")
    assert runner.invoke(app, args).exit_code == 2


def test_bad_port_is_a_usage_error(tmp_path: Path) -> None:
    assert runner.invoke(app, _args(tmp_path / "d", "--port", "70000")).exit_code == 2


def test_help_says_loopback_and_not_for_deployment() -> None:
    result = runner.invoke(app, ["serve", "--help"])
    assert result.exit_code == 0
    assert "127.0.0.1" in result.output and "Not for deployment" in result.output
