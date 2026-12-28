"""Tests for the main loop, using an in-memory backend."""

import argparse

import pytest

from newsdedup import dedup


class StopLoopError(Exception):
    """Raised instead of sleeping, to end daemon mode."""


class FakeBackend:
    """Backend whose calls fail while their name is in the failures list."""

    def __init__(self, articles):
        self.articles = articles
        self.failures = []
        self.read = []
        self.starred = []
        self.learned = []

    def _maybe_fail(self, call):
        if call in self.failures:
            self.failures.remove(call)
            raise OSError(call)

    def get_feeds(self):
        self._maybe_fail("get_feeds")
        return [argparse.Namespace(id=n, title=f"Feed {n}") for n in (1, 2)]

    def get_latest(self, feed_id, count):
        self.learned.append(feed_id)
        self._maybe_fail(f"get_latest {feed_id}")
        found = [a for a in self.articles if a.feed_id == feed_id]
        return sorted(found, key=lambda a: a.id, reverse=True)[:count]

    def get_unread_since(self, last_id):
        self._maybe_fail("get_unread_since")
        return [a for a in self.articles if a.unread and a.id > last_id]

    def mark_starred(self, article):
        self._maybe_fail("mark_starred")
        self.starred.append(article.id)

    def mark_read(self, article_id):
        self._maybe_fail("mark_read")
        self.read.append(article_id)
        next(a for a in self.articles if a.id == article_id).unread = False


@pytest.fixture
def backend(make_article):
    return FakeBackend(
        [
            make_article("Volcano erupts in Iceland", article_id=101, feed_id=1),
            make_article("Parliament passes the budget", article_id=102, feed_id=1),
            make_article("Volcano erupts in Iceland", article_id=103, feed_id=2),
        ]
    )


@pytest.fixture
def run(tmp_path, make_args, monkeypatch):
    """Run the main loop; daemon mode ends after the given number of polls."""
    state_file = tmp_path / "state"

    def _run(rss, polls=0, config=None, **arguments):
        sleeps = []

        def sleep(_seconds):
            sleeps.append(1)
            if len(sleeps) >= polls:
                raise StopLoopError

        monkeypatch.setattr(dedup.time, "sleep", sleep)
        args = make_args(daemon=polls > 0, **arguments)
        try:
            return dedup.run(rss, args, {"newsdedup": config or {}}, str(state_file))
        except StopLoopError:
            return None

    _run.state_file = state_file
    return _run


def test_single_run_marks_the_newer_duplicate_and_returns(run, backend):
    assert run(backend) is True
    assert backend.read == backend.starred == [103]
    assert run.state_file.read_text() == "103"


def test_failed_poll_does_not_mark_the_previous_batch(run, backend):
    original = backend.get_unread_since

    def fail_second_poll(last_id):
        if last_id:
            raise OSError("timeout")
        return original(last_id)

    backend.get_unread_since = fail_second_poll

    run(backend, polls=3)

    assert backend.read == [103]


@pytest.mark.parametrize("call", ["mark_starred", "mark_read"])
def test_failed_update_is_retried_without_marking_other_articles(run, backend, call):
    backend.failures = [call]

    run(backend, polls=1)
    assert backend.read == []
    assert run.state_file.read_text() == "102"

    run(backend, polls=2)
    assert backend.read == [103]


def test_failed_single_run_is_reported(run, backend):
    backend.failures = ["get_unread_since"]

    assert run(backend) is False


def test_lost_state_does_not_mark_the_kept_article(run, backend):
    run(backend)
    run.state_file.unlink()

    run(backend)

    assert backend.read == [103]


def test_restart_remembers_earlier_unread_articles(run, backend, make_article):
    run(backend)
    backend.articles.append(make_article("Parliament passes the budget", article_id=104, feed_id=2))

    run(backend)

    assert backend.read == [103, 104]


def test_dry_run_changes_nothing(run, backend, caplog):
    caplog.set_level("INFO")

    assert run(backend, dry_run=True) is True

    assert backend.read == backend.starred == []
    assert not run.state_file.exists()
    assert "Total duplicates found: 1" in caplog.text


def test_nostar_and_ignore(run, backend):
    run(backend, config={"ignore": "2"})
    assert backend.read == []
    run.state_file.unlink()

    run(backend, config={"nostar": "7, 2"})
    assert backend.read == [103]
    assert backend.starred == []


def test_only_failed_feeds_are_learned_again(run, backend):
    backend.failures = ["get_latest 2"]

    run(backend, polls=5, config={"learning_retry_interval": 2})

    assert backend.learned == [1, 2, 2]


def test_daemon_survives_failure_to_list_feeds(run, backend):
    backend.failures = ["get_feeds"]

    run(backend, polls=2)

    assert backend.read == [103]


def test_unknown_similarity_method_exits(run, backend):
    with pytest.raises(SystemExit):
        run(backend, config={"similarity_method": "bogus"})
