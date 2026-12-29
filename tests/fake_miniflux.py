"""Small Miniflux server for tests, following the rules of the real API that matter here."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

TOKEN = "secret-token"
DEFAULT_LIMIT = 100
MAX_LIMIT = 1000


def make_entry(entry_id, title, feed_id=1, **values):
    entry = {
        "id": entry_id,
        "title": title,
        "url": f"https://example.com/{entry_id}",
        "status": "unread",
        "starred": False,
        # The reverse of ID order, since the API sorts by published_at by default
        "published_at": 10_000_000 - entry_id,
        "feed": {"id": feed_id, "title": f"Feed {feed_id}"},
    }
    return entry | values


class FakeMiniflux:
    """Server state, and the HTTP server itself when used as a context manager."""

    def __init__(self):
        self.entries = {}
        self.categories = [{"id": 1, "title": "Tech"}, {"id": 2, "title": "News"}]
        self.feeds = [
            {"id": 1, "title": "Feed 1", "category": {"id": 2}},
            {"id": 2, "title": "Feed 2", "category": {"id": 1}},
        ]
        self.requests = []
        self.failing = set()

        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                url = urlsplit(self.path)
                fake.requests.append((self.command, url.path))
                if self.headers.get("X-Auth-Token") != TOKEN:
                    status, reply = 401, {"error_message": "Access Unauthorized"}
                elif (self.command, url.path) in fake.failing:
                    status, reply = 500, {"error_message": "Internal Server Error"}
                else:
                    status, reply = fake.reply(self.command, url.path, parse_qs(url.query), body)
                data = b"" if reply is None else json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                if status != 204:
                    self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_PUT = _handle  # noqa: N815

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        return self

    def __exit__(self, *_args):
        self.server.shutdown()
        self.server.server_close()

    def add(self, *entries):
        self.entries |= {entry["id"]: entry for entry in entries}

    def ids(self, **values):
        """Return the IDs of the entries that have all the given values."""
        return [n for n, e in sorted(self.entries.items()) if values.items() <= e.items()]

    def reply(self, method, path, query, body):  # noqa: PLR0911
        match method, path.removeprefix("/v1/").split("/"):
            case "GET", ["me"]:
                return 200, {"id": 1, "username": "test"}
            case "GET", ["feeds"]:
                return 200, self.feeds
            case "GET", ["categories"]:
                return 200, self.categories
            case "GET", ["entries"]:
                return self.get_entries(query)
            case "PUT", ["entries"]:
                for entry_id in body["entry_ids"]:
                    self.entries[entry_id]["status"] = body["status"]
                return 204, None
            case "PUT", ["entries", entry_id, "bookmark" | "star"]:
                entry = self.entries[int(entry_id)]
                entry["starred"] = not entry["starred"]
                return 204, None
        return 404, {"error_message": "Not Found"}

    def get_entries(self, query):
        def value(name, default):
            return type(default)(query.get(name, [default])[-1])

        limit = value("limit", DEFAULT_LIMIT)
        if limit > MAX_LIMIT:
            return 400, {"error_message": "limit is too high"}

        found = [
            entry
            for entry in self.entries.values()
            if entry["status"] in query.get("status", ["read", "unread"])
            and entry["id"] > value("after_entry_id", 0)
            and value("feed_id", entry["feed"]["id"]) == entry["feed"]["id"]
            and ("starred" not in query or entry["starred"])
        ]
        order = value("order", "published_at")
        found.sort(key=lambda entry: entry[order], reverse=value("direction", "asc") == "desc")
        offset = value("offset", 0)
        return 200, {"total": len(found), "entries": found[offset : offset + limit]}
