"""Find duplicates among new articles and mark them."""
#
# Copyright (C) 2015-2025 PR <code@reuteras.se>

import logging
import sys
import time

from newsdedup.config import load_state, parse_feed_ids, save_state
from newsdedup.history import MIN_HISTORY_SIZE, History
from newsdedup.similarity import SIMILARITY_METHODS, normalize_title, normalize_url, score_titles

DEFAULT_MAXCOUNT = 50

logger = logging.getLogger(__name__)


def learn_feeds(rss, feeds, history, maxcount):
    """Add the latest maxcount articles from each feed to the history.

    Returns the feeds that could not be read, so that they can be retried.
    """
    failed = []
    for feed in feeds:
        try:
            articles = rss.get_latest(feed.id, maxcount)
        except Exception as error:  # pylint: disable=broad-except
            logger.warning(
                "Could not learn from '%s': %s: %s", feed.title, type(error).__name__, error
            )
            failed.append(feed)
            continue
        for article in articles:
            history.add(article)
        logger.debug("Learned %d titles from '%s'", len(articles), feed.title)

    logger.info("History holds %d articles.", len(history))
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
    queue, head, ratio, similarity_method="token_sort", internal_only_feeds=frozenset()
):
    """Return the similarity with the first matching title in queue, or 0."""
    normalized_title = normalize_title(head.title)
    for item in queue:
        if not is_candidate(item, head, internal_only_feeds):
            continue

        similarity = score_titles(item.normalized_title, normalized_title, similarity_method)
        if similarity > ratio:
            logger.info("### Old title: %s", item.title)
            logger.info("### New: %s: %s", head.feed_title, head.title)
            logger.info("### Ratio: %.0f (method: %s)", similarity, similarity_method)
            return similarity
    return 0


def check_url_duplicate(queue, head, internal_only_feeds=frozenset()):
    """Check if the normalized URL of head is already in queue."""
    if not head.link:
        return False

    normalized_url = normalize_url(head.link)
    for item in queue:
        if normalized_url == item.url and is_candidate(item, head, internal_only_feeds):
            logger.info("### URL duplicate found: %s: %s", head.feed_title, head.title)
            logger.info("### URL: %s", normalized_url)
            return True

    return False


def handle_known_news(rss, head, nostar_list, dry_run=False):
    """Mark read and add star. Might change in the future."""
    star = str(head.feed_id) not in nostar_list
    if not dry_run:
        if star:
            rss.mark_starred(head)
        rss.mark_read(head.id)

    action = "WOULD MARK" if dry_run else "MARKED"
    status = "READ+STARRED" if star else "READ"
    logger.info("[%s %s] %s: %s", action, status, head.feed_title, head.title)


def process_new_articles(rss, history, configuration, last_id, dry_run=False):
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
        logger.warning("Could not get unread articles: %s: %s", type(error).__name__, error)
        return last_id, False

    if dry_run:
        logger.info("=== DRY RUN MODE ===")
        logger.info("Found %d unread articles to check.", len(headlines))

    duplicate_count = 0
    for head in headlines:
        logger.debug("%s: %s", head.feed_title, head.title)

        if str(head.feed_id) not in ignore_list and (
            (check_urls and check_url_duplicate(history, head, internal_only_feeds))
            or compare_to_queue(history, head, ratio, similarity_method, internal_only_feeds)
        ):
            try:
                handle_known_news(rss, head, nostar_list, dry_run)
            except Exception as error:  # pylint: disable=broad-except
                logger.warning(
                    "Could not update '%s', will retry: %s: %s",
                    head.title,
                    type(error).__name__,
                    error,
                )
                return last_id, False
            duplicate_count += 1

        history.add(head)
        last_id = head.id

    if dry_run:
        logger.info("Total duplicates found: %d", duplicate_count)
        logger.info("=== END DRY RUN ===")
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
    logger.debug("Starting after article ID %d", last_id)

    history = None
    failed_feeds = []
    iteration = 0
    while True:
        complete = False
        if history is None:
            try:
                feeds = rss.get_feeds()
            except Exception as error:  # pylint: disable=broad-except
                logger.warning("Could not get feeds: %s: %s", type(error).__name__, error)
            else:
                history = History(max(MIN_HISTORY_SIZE, maxcount * len(feeds)))
                failed_feeds = learn_feeds(rss, feeds, history, maxcount)
        elif failed_feeds and iteration % retry_interval == 0:
            failed_feeds = learn_feeds(rss, failed_feeds, history, maxcount)

        if history is not None:
            previous_id = last_id
            last_id, complete = process_new_articles(
                rss, history, configuration, last_id, args.dry_run
            )
            # A dry run must not affect which articles the next real run checks
            if last_id != previous_id and not args.dry_run:
                save_state(last_id, state_file)

        if args.dry_run or not args.daemon:
            return complete

        logger.debug("Sleeping.")
        time.sleep(sleeptime)
        iteration += 1
