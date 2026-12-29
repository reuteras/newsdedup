import argparse
import sys

import pytest

from newsdedup import list_feeds


class FakeBackend:
    """Backend with three feeds in two categories, and one feed without a known category."""

    def __init__(self, categories_fail=False):
        self.categories_fail = categories_fail
        self.feed_requests = 0

    def get_feeds(self):
        self.feed_requests += 1
        feeds = [(1, "Unknown", None), (2, "News A", 20), (3, "Tech", 10), (4, "News B", 20)]
        return [argparse.Namespace(id=i, title=t, category_id=c) for i, t, c in feeds]

    def get_categories(self):
        if self.categories_fail:
            raise OSError("timeout")
        return [argparse.Namespace(id=10, title="Tech"), argparse.Namespace(id=20, title="News")]


def test_feeds_are_grouped_by_category_with_one_request(capsys):
    backend = FakeBackend()

    list_feeds.list_feeds(backend)

    assert capsys.readouterr().out.splitlines() == ["3 Tech", "2 News A", "4 News B", "1 Unknown"]
    assert backend.feed_requests == 1


def test_all_feeds_are_listed_once_when_categories_fail(capsys):
    list_feeds.list_feeds(FakeBackend(categories_fail=True))

    lines = capsys.readouterr().out.splitlines()
    assert lines[1:] == ["1 Unknown", "2 News A", "3 Tech", "4 News B"]


@pytest.mark.parametrize(
    ("arguments", "expected"), [([], "newsdedup.toml"), (["other.toml"], "other.toml")]
)
def test_configuration_file_can_be_chosen(monkeypatch, arguments, expected):
    used = []
    monkeypatch.setattr(sys, "argv", ["list-feeds", *arguments])
    monkeypatch.setattr(list_feeds, "read_configuration", used.append)
    monkeypatch.setattr(list_feeds, "init_backend", lambda _config: FakeBackend())

    list_feeds.main()

    assert used == [expected]
