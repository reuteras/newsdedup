"""Bounded history of articles to compare new articles with."""

from collections import deque

from newsdedup.similarity import normalize_title, normalize_url

MIN_HISTORY_SIZE = 5000


class LearnedArticle:
    """Store metadata about learned articles for comparison."""

    def __init__(self, title, url, feed_id, article_id=0):
        """Initialize learned article."""
        self.title = title
        self.normalized_title = normalize_title(title)
        self.url = url
        self.feed_id = feed_id
        self.id = article_id


class History:
    """Bounded collection of known articles, holding each article at most once."""

    def __init__(self, maxlen=MIN_HISTORY_SIZE):
        """Initialize an empty history."""
        self.maxlen = maxlen
        self._articles = deque()
        self._ids = set()

    def __iter__(self):
        """Iterate over the known articles, oldest addition first."""
        return iter(self._articles)

    def __len__(self):
        """Return the number of known articles."""
        return len(self._articles)

    def add(self, article):
        """Remember a backend article, dropping the oldest one when full."""
        if article.id in self._ids:
            return
        self._ids.add(article.id)
        self._articles.append(
            LearnedArticle(
                title=article.title,
                url=normalize_url(article.link) if article.link else "",
                feed_id=article.feed_id,
                article_id=article.id,
            )
        )
        while len(self._articles) > self.maxlen:
            self._ids.discard(self._articles.popleft().id)
