import pytest

from newsdedup.backend import MinifluxBackend


class FakeClient:
    """In-memory Miniflux client that follows the server's sorting and paging rules."""

    def __init__(self, entries):
        self.entries = entries
        self.requests = 0
        self.toggled = []

    def get_entries(
        self,
        status=("read", "unread"),
        order="published_at",
        direction="asc",
        limit=100,
        offset=0,
        after_entry_id=0,
        feed_id=None,
    ):
        self.requests += 1
        entries = [
            entry
            for entry in self.entries
            if entry["status"] in status
            and entry["id"] > after_entry_id
            and feed_id in (None, entry["feed"]["id"])
        ]
        entries.sort(key=lambda entry: entry[order], reverse=direction == "desc")
        return {"total": len(entries), "entries": entries[offset : offset + limit]}

    def toggle_bookmark(self, entry_id):
        self.toggled.append(entry_id)


def make_entry(entry_id, status="unread", starred=False):
    return {
        "id": entry_id,
        "title": f"Title {entry_id}",
        "url": f"https://example.com/{entry_id}",
        "status": status,
        "starred": starred,
        # Publication order is the reverse of ID order
        "published_at": 10_000_000 - entry_id,
        "feed": {"id": 1, "title": "Feed"},
    }


@pytest.fixture
def make_backend():
    def _make(entries):
        backend = MinifluxBackend("https://example.com", "token")
        backend.client = FakeClient(entries)
        return backend

    return _make


def test_get_unread_since_returns_every_page_in_id_order(make_backend):
    backend = make_backend([make_entry(n) for n in range(1, 451)])

    assert [a.id for a in backend.get_unread_since(10)] == list(range(11, 451))


def test_get_latest_returns_newest_articles_with_few_requests(make_backend):
    entries = [make_entry(n, status="read") for n in range(1_000_000, 1_000_300)]
    backend = make_backend(entries)

    assert [a.id for a in backend.get_latest(1, 50)] == list(range(1_000_299, 1_000_249, -1))
    assert backend.client.requests == 1


def test_get_latest_pages_and_stops_at_the_last_article(make_backend):
    backend = make_backend([make_entry(n) for n in range(1, 251)])

    assert len(backend.get_latest(1, 1000)) == 250
    assert backend.client.requests == 2


def test_mark_starred_leaves_starred_articles_alone(make_backend):
    backend = make_backend([make_entry(1, starred=True), make_entry(2)])

    for article in backend.get_unread_since(0):
        backend.mark_starred(article)

    assert backend.client.toggled == [2]
