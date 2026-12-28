import argparse

import pytest

from newsdedup.unstar import unstar_unread

PAGE_SIZE = 2


class FakeBackend:
    """Backend that returns starred articles in pages, lowest ID first."""

    def __init__(self, articles):
        self.starred = {article.id: article for article in articles}

    def get_headlines(self, view_mode, since_id=0):
        assert view_mode == "starred"
        return [self.starred[n] for n in sorted(self.starred) if n > since_id][:PAGE_SIZE]

    def toggle_starred(self, article_id):
        del self.starred[article_id]


@pytest.fixture
def answer(make_article, monkeypatch):
    """Run unstar on five articles with the given answers, one article per question.

    Returns the IDs that are still starred. Asking more questions than there are
    answers fails with StopIteration.
    """

    def _answer(answers):
        # Feed order is the reverse of ID order
        backend = FakeBackend(
            [make_article(f"Title {n}", article_id=n, feed_id=10 - n) for n in range(1, 6)]
        )
        replies = iter(answers)
        monkeypatch.setattr("builtins.input", lambda _prompt: next(replies))
        unstar_unread(backend, argparse.Namespace(limit=1, notrack=False))
        assert next(replies, None) is None
        return sorted(backend.starred)

    return _answer


def test_answering_no_shows_every_article_once_and_ends(answer):
    assert answer("nnnnn") == [1, 2, 3, 4, 5]


def test_answering_yes_unstars_every_article(answer):
    assert answer("yyyyy") == []


def test_mixed_answers_unstar_only_the_chosen_articles(answer):
    # Shown by feed within each page: 2, 1, 4, 3, 5
    assert answer("ynnyn") == [1, 4, 5]


def test_quit_stops_at_once(answer):
    with pytest.raises(SystemExit):
        answer("q")
