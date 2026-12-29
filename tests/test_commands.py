"""Run the commands over HTTP against a fake Miniflux server."""

import logging
import subprocess
import sys
from pathlib import Path

import pytest
from fake_miniflux import TOKEN, FakeMiniflux, make_entry

from newsdedup import cli, dedup, list_feeds, unstar

STATE_FILE = Path(".newsdedup_state")


def write_config(server, name="newsdedup.toml", token=TOKEN, extra=""):
    Path(name).write_text(
        f'[miniflux]\nhostname = "{server.url}/"\napi_token = "{token}"\n[newsdedup]\n{extra}\n'
    )


@pytest.fixture
def server(tmp_path, monkeypatch):
    """Start a server, and change to a directory with a configuration file for it."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    with FakeMiniflux() as fake:
        write_config(fake)
        yield fake


@pytest.fixture
def story(server):
    """Add an article, an unrelated one and a duplicate of the first."""
    server.add(
        make_entry(101, "Volcano erupts in Iceland"),
        make_entry(102, "Parliament passes the budget"),
        make_entry(103, "VOLCANO ERUPTS IN ICELAND!", feed_id=2),
    )
    return server


@pytest.fixture
def run(monkeypatch):
    """Run a command and return its exit status, restoring its logging setup afterwards."""
    logger = logging.getLogger("newsdedup")
    monkeypatch.setattr(logger, "handlers", logger.handlers)
    level = logger.level

    def _run(main, *arguments):
        monkeypatch.setattr(sys, "argv", ["command", *arguments])
        try:
            main()
        except SystemExit as error:
            return error.code or 0
        return 0

    yield _run
    logger.setLevel(level)


@pytest.fixture
def answers(monkeypatch):
    """Set the answers to give; asking for more fails the test."""
    replies = []
    monkeypatch.setattr("builtins.input", lambda _prompt: replies.pop(0))
    return replies


def test_duplicate_is_marked_read_and_starred(story, run):
    assert run(cli.main) == 0

    assert story.ids(status="read") == story.ids(starred=True) == [103]
    assert STATE_FILE.read_text() == "103"


def test_dry_run_only_reads(story, run, capsys):
    assert run(cli.main, "--dry-run") == 0

    assert {method for method, _path in story.requests} == {"GET"}
    assert not STATE_FILE.exists()
    assert "[WOULD MARK READ+STARRED] Feed 2: VOLCANO" in capsys.readouterr().out


def test_starred_duplicate_stays_starred(story, run):
    story.entries[103]["starred"] = True

    assert run(cli.main) == 0

    assert story.ids(status="read", starred=True) == [103]


def test_every_page_of_unread_articles_is_checked(server, run):
    # No title is above 100, so that only the URL matches
    write_config(server, extra="ratio = 100")
    server.add(*(make_entry(n, f"Title {n}") for n in range(1, 451)))
    server.add(make_entry(451, "Last", feed_id=2, url="https://example.com/1?utm_source=x"))

    assert run(cli.main) == 0

    assert server.ids(status="read") == [451]
    assert STATE_FILE.read_text() == "451"


def test_failed_update_is_retried_by_the_next_run(story, run):
    story.failing.add(("PUT", "/v1/entries"))
    assert run(cli.main) == 1
    assert story.ids(status="read") == []
    assert STATE_FILE.read_text() == "102"

    story.failing.clear()
    assert run(cli.main) == 0
    assert story.ids(status="read") == story.ids(starred=True) == [103]


def test_wrong_token_is_reported(story, run, capsys):
    write_config(story, token="wrong")

    assert run(cli.main) == 1

    assert "authentication failed" in capsys.readouterr().out
    assert story.requests == [("GET", "/v1/me")]


def test_missing_token_is_reported(story, run, capsys):
    write_config(story, token="")

    assert run(cli.main) == 1

    assert "requires 'hostname' and 'api_token'" in capsys.readouterr().out
    assert story.requests == []


def test_unwritable_state_file_gives_a_warning(story, run, capsys):
    STATE_FILE.mkdir()

    assert run(cli.main) == 0

    assert "Could not save state" in capsys.readouterr().out
    assert story.ids(status="read") == [103]


def test_ctrl_c_ends_daemon_mode_and_keeps_the_state(story, run, monkeypatch):
    def interrupt(_seconds):
        raise KeyboardInterrupt

    monkeypatch.setattr(dedup.time, "sleep", interrupt)

    assert run(cli.main, "--daemon") == 0

    assert STATE_FILE.read_text() == "103"


def test_python_m_newsdedup(story):
    result = subprocess.run(
        [sys.executable, "-m", "newsdedup", "--verbose"], capture_output=True, text=True, check=True
    )

    assert "[MARKED READ+STARRED] Feed 2: VOLCANO" in result.stdout
    assert story.ids(status="read") == [103]


@pytest.mark.parametrize("command", [cli, unstar])
@pytest.mark.parametrize(("options", "expected"), [([], []), (["--quiet"], [True])])
def test_quiet_captures_warnings(server, run, monkeypatch, command, options, expected):
    captured = []
    monkeypatch.setattr(logging, "captureWarnings", captured.append)

    assert run(command.main, *options) == 0

    assert captured == expected


def test_list_feeds_groups_by_category(server, run, capsys):
    write_config(server, name="other.toml")
    Path("newsdedup.toml").unlink()

    assert run(list_feeds.main, "other.toml") == 0

    assert capsys.readouterr().out.splitlines() == ["2 Feed 2", "1 Feed 1"]


def test_unstar_asks_for_every_starred_article_once(server, run, answers):
    server.add(*(make_entry(n, f"Title {n}", starred=True) for n in range(1, 251)))
    server.add(make_entry(251, "Not starred"))
    # Pages of 100, 100 and 50 articles, with 50 articles per question
    answers.extend(["y", "n", "n", "y", "n"])

    assert run(unstar.main, "--limit", "50") == 0

    assert answers == []
    assert server.ids(starred=True) == [*range(51, 151), *range(201, 251)]


def test_unstar_quit_leaves_the_rest(server, run, answers):
    server.add(*(make_entry(n, f"Title {n}", starred=True) for n in range(1, 41)))
    answers.extend(["y", "q"])

    # 20 articles per question by default
    assert run(unstar.main) == 0

    assert server.ids(starred=True) == list(range(21, 41))


@pytest.mark.parametrize(
    ("options", "url"),
    [([], "https://example.com/a?utm_source=x"), (["--notrack"], "https://example.com/a")],
)
def test_unstar_notrack_shortens_urls(server, run, answers, capsys, options, url):
    write_config(server, name="other.toml")
    server.add(make_entry(1, "Title", starred=True, url="https://example.com/a?utm_source=x"))
    answers.append("n")

    assert run(unstar.main, *options, "other.toml") == 0

    assert f"1: Feed 1: Title: {url}\n" in capsys.readouterr().out
