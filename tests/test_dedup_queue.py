from newsdedup.dedup import check_url_duplicate, compare_to_queue
from newsdedup.history import History, LearnedArticle


def test_compare_to_queue_detects_cross_feed_duplicate(make_article):
    queue = [LearnedArticle(title="Apple releases new iPhone", url="", feed_id=1)]
    head = make_article(title="Apple releases new iPhone today", feed_title="Feed2", feed_id=2)

    result = compare_to_queue(queue, head, ratio=80)

    assert result > 80


def test_compare_to_queue_returns_zero_for_unrelated_titles(make_article):
    queue = [LearnedArticle(title="Completely different story", url="", feed_id=1)]
    head = make_article(title="Apple releases new iPhone today", feed_title="Feed2", feed_id=2)

    result = compare_to_queue(queue, head, ratio=80)

    assert result == 0


def test_compare_to_queue_internal_only_ignores_other_feeds(make_article):
    queue = [LearnedArticle(title="Apple releases new iPhone", url="", feed_id=1)]
    head = make_article(title="Apple releases new iPhone today", feed_title="Feed2", feed_id=2)

    result = compare_to_queue(queue, head, ratio=80, internal_only_feeds={2})

    assert result == 0


def test_compare_to_queue_matches_within_same_feed(make_article):
    queue = [LearnedArticle(title="Apple releases new iPhone", url="", feed_id=1)]
    head = make_article(title="Apple releases new iPhone again", feed_title="Feed1", feed_id=1)

    assert compare_to_queue(queue, head, ratio=80) > 80
    assert compare_to_queue(queue, head, 80, internal_only_feeds={1}) > 80


def test_article_never_matches_itself_or_a_newer_article(make_article):
    url = "https://example.com/a"
    queue = [LearnedArticle("Same title", url, 1, article_id=n) for n in (5, 6)]
    head = make_article(title="Same title", link=url, article_id=5)

    assert compare_to_queue(queue, head, ratio=80) == 0
    assert check_url_duplicate(queue, head) is False


def test_check_url_duplicate_false_when_head_has_no_link(make_article):
    head = make_article(title="x", link="", feed_id=1)

    assert check_url_duplicate([], head) is False


def test_check_url_duplicate_true_for_matching_normalized_url(make_article):
    queue = [LearnedArticle(title="t", url="https://example.com/a", feed_id=1)]
    head = make_article(title="different", link="https://example.com/a?utm_source=x", feed_id=2)

    assert check_url_duplicate(queue, head) is True


def test_check_url_duplicate_internal_only_ignores_other_feeds(make_article):
    queue = [LearnedArticle(title="t", url="https://example.com/a", feed_id=1)]
    head = make_article(title="different", link="https://example.com/a", feed_id=2)

    result = check_url_duplicate(queue, head, internal_only_feeds={2})

    assert result is False


def test_check_url_duplicate_matches_within_same_feed(make_article):
    queue = [LearnedArticle(title="t", url="https://example.com/a", feed_id=1)]
    head = make_article(title="t2", link="https://example.com/a", feed_id=1)

    assert check_url_duplicate(queue, head) is True


def test_history_is_bounded_and_ignores_known_articles(make_article):
    history = History(maxlen=2)
    for article_id in (1, 1, 2, 3):
        history.add(make_article(title=str(article_id), article_id=article_id))

    assert [item.id for item in history] == [2, 3]
