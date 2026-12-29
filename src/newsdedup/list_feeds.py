"""List feeds."""
#
# Copyright (C) 2021 PR <code@reuteras.se>

import argparse

from newsdedup.backend import init_backend
from newsdedup.config import read_configuration


def list_feeds(rss_api):
    """Print the ID and title of all feeds, grouped by category."""
    feeds = rss_api.get_feeds()
    try:
        order = {category.id: n for n, category in enumerate(rss_api.get_categories())}
    except Exception as error:  # pylint: disable=broad-except
        print(f"Could not get categories, listing feeds without grouping: {error}")
        order = {}

    # Feeds without a known category are listed last
    for feed in sorted(feeds, key=lambda feed: order.get(feed.category_id, len(order))):
        print(feed.id, feed.title)


def main():
    """Main function to handle arguments."""
    parser = argparse.ArgumentParser(
        prog="list-feeds",
        description="List the IDs and titles of all feeds in Miniflux.",
    )
    parser.add_argument(
        "configFile",
        metavar="newsdedup.toml",
        default="newsdedup.toml",
        nargs="?",
        help="Configuration file (default: newsdedup.toml)",
    )
    args = parser.parse_args()

    list_feeds(init_backend(read_configuration(args.configFile)))
