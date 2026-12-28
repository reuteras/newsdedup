import sys

import pytest

from newsdedup import cli


@pytest.mark.parametrize(("complete", "code"), [(True, None), (False, 1)])
def test_main_exit_status(monkeypatch, complete, code):
    monkeypatch.setattr(sys, "argv", ["newsdedup"])
    monkeypatch.setattr(cli, "read_configuration", lambda _file: {})
    monkeypatch.setattr(cli, "init_backend", lambda _config: None)
    monkeypatch.setattr(cli, "run", lambda *_args: complete)

    if code is None:
        cli.main()
    else:
        with pytest.raises(SystemExit) as error:
            cli.main()
        assert error.value.code == code


@pytest.mark.parametrize(
    ("option", "shown"),
    [
        (None, ["warning"]),
        ("--verbose", ["info", "warning"]),
        ("--dry-run", ["info", "warning"]),
        ("--debug", ["debug", "info", "warning"]),
    ],
)
def test_logging_levels(monkeypatch, capsys, option, shown):
    def log_all(*_args):
        for level in ("debug", "info", "warning"):
            getattr(cli.logger, level)("test %s", level)
        return True

    monkeypatch.setattr(sys, "argv", ["newsdedup", "--daemon", *([option] if option else [])])
    monkeypatch.setattr(cli, "read_configuration", lambda _file: {})
    monkeypatch.setattr(cli, "init_backend", lambda _config: None)
    monkeypatch.setattr(cli, "run", log_all)

    cli.main()

    lines = [line for line in capsys.readouterr().out.splitlines() if line.startswith("test ")]
    assert lines == [f"test {level}" for level in shown]
