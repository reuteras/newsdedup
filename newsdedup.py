#!/usr/bin/env python3
"""News deduplication for Miniflux RSS reader."""
#
# Copyright (C) 2015-2025 PR <code@reuteras.se>

import argparse
import logging
import sys
import time
import tomllib
from collections import deque
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from rapidfuzz import fuzz, utils

from backends import create_backend

# Constants
DEFAULT_MAXCOUNT = 50
MIN_HISTORY_SIZE = 5000
# Besides everything that starts with utm_
TRACKING_PARAMS = {"fbclid", "gclid", "msclkid", "mc_cid", "mc_eid"}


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


def read_configuration(config_file):
    """Read TOML configuration file."""
    config_path = Path(config_file)
    if not config_path.exists():
        print(f"Configuration file not found: {config_file}", flush=True)
        sys.exit(1)

    try:
        with open(config_path, "rb") as f:
            config = tomllib.load(f)
    except Exception as e:
        print(f"Error reading configuration file: {e}", flush=True)
        sys.exit(1)

    if not config:
        print("Configuration file is empty.", flush=True)
        sys.exit(1)

    return config


def load_state(state_file=".newsdedup_state"):
    """Load the last processed article ID from state file."""
    state_path = Path(state_file)
    if state_path.exists():
        try:
            with open(state_path) as f:
                return int(f.read().strip())
        except Exception:  # pylint: disable=broad-except
            pass
    return 0


def save_state(last_id, state_file=".newsdedup_state"):
    """Save the last processed article ID to state file."""
    try:
        with open(state_file, "w") as f:
            f.write(str(last_id))
    except Exception as e:  # pylint: disable=broad-except
        print(f"Warning: Could not save state: {e}", flush=True)


def init_backend(config):
    """Initialize Miniflux RSS backend."""
    try:
        return create_backend(config)
    except Exception as error:  # pylint: disable=broad-except
        print(f"Could not initialize Miniflux backend: {error}", flush=True)
        sys.exit(1)


def is_tracking_param(param):
    """Tell if a name=value query part is only used for tracking."""
    name = param.split("=", 1)[0].lower()
    return name.startswith("utm_") or name in TRACKING_PARAMS


def normalize_url(url):
    """Normalize URL by removing tracking parameters, fragments and http/https differences."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return url

    scheme = "https" if parts.scheme == "http" else parts.scheme
    query = "&".join(
        param for param in parts.query.split("&") if param and not is_tracking_param(param)
    )
    return urlunsplit((scheme, parts.netloc.lower(), parts.path, query, ""))


def normalize_title(title):
    """Lowercase title and replace punctuation with spaces."""
    return utils.default_process(title)


def jaccard_similarity(str1, str2):
    """Calculate Jaccard similarity between two strings."""
    words1 = set(str1.lower().split())
    words2 = set(str2.lower().split())

    if not words1 or not words2:
        return 0

    return int(len(words1 & words2) / len(words1 | words2) * 100)


def combined_similarity(title1, title2):
    """Return the best of token_sort and jaccard.

    token_set is left out since it gives 100 whenever all words of one title are
    in the other, for example "Apple" and "Apple sues former chip engineer".
    """
    return max(fuzz.token_sort_ratio(title1, title2), jaccard_similarity(title1, title2))


SIMILARITY_METHODS = {
    "token_sort": fuzz.token_sort_ratio,
    "token_set": fuzz.token_set_ratio,
    "partial": fuzz.partial_ratio,
    "jaccard": jaccard_similarity,
    "combined": combined_similarity,
}


def score_titles(normalized1, normalized2, method):
    """Calculate similarity between two titles that are already normalized."""
    # Titles with nothing left to compare must not count as identical
    if not normalized1 or not normalized2:
        return 0
    return SIMILARITY_METHODS[method](normalized1, normalized2)


def calculate_similarity(title1, title2, method="token_sort"):
    """Calculate similarity (0-100) between two titles, ignoring case and punctuation."""
    return score_titles(normalize_title(title1), normalize_title(title2), method)


def learn_feeds(rss, feeds, history, arguments, maxcount):
    """Add the latest maxcount articles from each feed to the history.

    Returns the feeds that could not be read, so that they can be retried.
    """
    failed = []
    for feed in feeds:
        try:
            articles = rss.get_latest(feed.id, maxcount)
        except Exception as error:  # pylint: disable=broad-except
            print_time_message(
                arguments, f"Could not learn from '{feed.title}': {type(error).__name__}: {error}"
            )
            failed.append(feed)
            continue
        for article in articles:
            history.add(article)
        if arguments.debug:
            print_time_message(
                arguments, f"Debug: Learned {len(articles)} titles from '{feed.title}'"
            )

    if arguments.verbose:
        print_time_message(arguments, f"History holds {len(history)} articles.")
    return failed


def is_candidate(item, head, internal_only_feeds):
    """Tell if head may be a duplicate of item.

    Only the newer of two articles is ever a duplicate. This guarantees that an
    article can't match itself and that one article of every story is kept.
    """
    if item.id >= head.id:
        return False
    return head.feed_id not in internal_only_feeds or item.feed_id == head.feed_id


def compare_to_queue(
    queue, head, ratio, arguments, similarity_method="token_sort", internal_only_feeds=frozenset()
):
    """Return the similarity with the first matching title in queue, or 0."""
    normalized_title = normalize_title(head.title)
    for item in queue:
        if not is_candidate(item, head, internal_only_feeds):
            continue

        similarity = score_titles(item.normalized_title, normalized_title, similarity_method)
        if similarity > ratio:
            if arguments.verbose:
                print_time_message(arguments, "### Old title: " + item.title)
                print_time_message(arguments, "### New: " + head.feed_title + ": " + head.title)
                print_time_message(
                    arguments,
                    f"### Ratio: {similarity} (method: {similarity_method})",
                )
            return similarity
    return 0


def check_url_duplicate(queue, head, arguments, internal_only_feeds=frozenset()):
    """Check if the normalized URL of head is already in queue."""
    if not head.link:
        return False

    normalized_url = normalize_url(head.link)
    for item in queue:
        if normalized_url == item.url and is_candidate(item, head, internal_only_feeds):
            if arguments.verbose:
                print_time_message(
                    arguments, f"### URL duplicate found: {head.feed_title}: {head.title}"
                )
                print_time_message(arguments, f"### URL: {normalized_url}")
            return True

    return False


def handle_known_news(rss, head, nostar_list, arguments):
    """Mark read and add star. Might change in the future."""
    star = str(head.feed_id) not in nostar_list
    if not arguments.dry_run:
        if star:
            rss.mark_starred(head)
        rss.mark_read(head.id)

    if arguments.verbose or arguments.dry_run:
        action = "WOULD MARK" if arguments.dry_run else "MARKED"
        status = "READ+STARRED" if star else "READ"
        print_time_message(arguments, f"[{action} {status}] {head.feed_title}: {head.title}")


def print_time_message(arguments, message):
    """Print time and message."""
    if arguments.daemon:
        print(message, flush=True)
    else:
        print(time.strftime("%Y-%m-%d %H:%M:%S:", time.gmtime()), message, flush=True)


def parse_feed_ids(value):
    """Return feed IDs, given as a list or a comma-separated string, as a set of strings."""
    if isinstance(value, str):
        value = value.split(",")
    return {str(item).strip() for item in value} - {""}


def process_new_articles(rss, history, arguments, configuration, last_id):
    """Check all unread articles newer than last_id once.

    Returns (last_id, complete), where last_id is the last article that was fully
    handled. When an update fails, processing stops before that article so that the
    next call starts with it again.
    """
    newsdedup_config = configuration.get("newsdedup", {})
    ignore_list = parse_feed_ids(newsdedup_config.get("ignore", ""))
    nostar_list = parse_feed_ids(newsdedup_config.get("nostar", ""))
    ratio = int(newsdedup_config.get("ratio", 80))
    similarity_method = newsdedup_config.get("similarity_method", "combined")
    check_urls = newsdedup_config.get("check_urls", True)
    internal_only_feeds = set(configuration.get("feeds", {}).get("internal_only", []))

    try:
        headlines = rss.get_unread_since(last_id)
    except Exception as error:  # pylint: disable=broad-except
        print_time_message(
            arguments, f"Could not get unread articles: {type(error).__name__}: {error}"
        )
        return last_id, False

    if arguments.dry_run:
        print_time_message(arguments, "=== DRY RUN MODE ===")
        print_time_message(arguments, f"Found {len(headlines)} unread articles to check.")

    duplicate_count = 0
    for head in headlines:
        if arguments.verbose:
            print_time_message(arguments, head.feed_title + ": " + head.title)

        if str(head.feed_id) not in ignore_list and (
            (check_urls and check_url_duplicate(history, head, arguments, internal_only_feeds))
            or compare_to_queue(
                history, head, ratio, arguments, similarity_method, internal_only_feeds
            )
        ):
            try:
                handle_known_news(rss, head, nostar_list, arguments)
            except Exception as error:  # pylint: disable=broad-except
                print_time_message(
                    arguments,
                    f"Could not update '{head.title}', will retry: {type(error).__name__}: {error}",
                )
                return last_id, False
            duplicate_count += 1

        history.add(head)
        last_id = head.id

    if arguments.dry_run:
        print_time_message(arguments, f"Total duplicates found: {duplicate_count}")
        print_time_message(arguments, "=== END DRY RUN ===")
    return last_id, True


def run(rss, args, configuration, state_file=".newsdedup_state"):
    """Check for duplicates once, or repeatedly in daemon mode.

    Returns True if the last check completed without errors.
    """
    newsdedup_config = configuration.get("newsdedup", {})
    maxcount = int(newsdedup_config.get("maxcount", DEFAULT_MAXCOUNT))
    sleeptime = int(newsdedup_config.get("sleep", 60))
    retry_interval = max(1, int(newsdedup_config.get("learning_retry_interval", 10)))

    similarity_method = newsdedup_config.get("similarity_method", "combined")
    if similarity_method not in SIMILARITY_METHODS:
        print(
            f"Unknown similarity_method '{similarity_method}', "
            f"use one of: {', '.join(SIMILARITY_METHODS)}",
            flush=True,
        )
        sys.exit(1)

    last_id = load_state(state_file)
    if args.debug:
        print_time_message(args, f"Debug: Starting after article ID {last_id}")

    history = None
    failed_feeds = []
    iteration = 0
    while True:
        complete = False
        if history is None:
            try:
                feeds = rss.get_feeds()
            except Exception as error:  # pylint: disable=broad-except
                print_time_message(args, f"Could not get feeds: {type(error).__name__}: {error}")
            else:
                history = History(max(MIN_HISTORY_SIZE, maxcount * len(feeds)))
                failed_feeds = learn_feeds(rss, feeds, history, args, maxcount)
        elif failed_feeds and iteration % retry_interval == 0:
            failed_feeds = learn_feeds(rss, failed_feeds, history, args, maxcount)

        if history is not None:
            previous_id = last_id
            last_id, complete = process_new_articles(rss, history, args, configuration, last_id)
            # A dry run must not affect which articles the next real run checks
            if last_id != previous_id and not args.dry_run:
                save_state(last_id, state_file)

        if args.dry_run or not args.daemon:
            return complete

        if args.debug:
            print_time_message(args, "Sleeping.")
        time.sleep(sleeptime)
        iteration += 1


def main():
    """Main function to handle arguments and run deduplication."""
    parser = argparse.ArgumentParser(
        prog="newsdedup",
        description="Deduplicate RSS articles in Miniflux.",
        epilog="Report bugs at https://github.com/reuteras/newsdedup/issues",
    )
    parser.add_argument(
        "configFile",
        metavar="newsdedup.toml",
        default="newsdedup.toml",
        nargs="?",
        help="Configuration file (default: newsdedup.toml)",
    )
    parser.add_argument(
        "-d",
        "--debug",
        action="store_true",
        help="Enable debug output",
    )
    parser.add_argument("-D", "--daemon", action="store_true", help="Run in daemon mode")
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress SSL warnings")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable verbose output")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be marked as duplicates without making changes",
    )
    args = parser.parse_args()

    if args.quiet:
        logging.captureWarnings(True)
    print("Starting newsdedup...", flush=True)
    configuration = read_configuration(args.configFile)
    print("Configuration loaded", flush=True)
    rss_api = init_backend(configuration)
    print("Miniflux backend initialized", flush=True)

    try:
        complete = run(rss_api, args, configuration)
    except KeyboardInterrupt:
        sys.exit(0)
    if not complete:
        sys.exit(1)


if __name__ == "__main__":
    main()
