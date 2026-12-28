"""Command line interface for newsdedup."""

import argparse
import logging
import sys
import time

from newsdedup.backend import init_backend
from newsdedup.config import read_configuration
from newsdedup.dedup import run

logger = logging.getLogger(__name__)


def setup_logging(args):
    """Log to stdout, with timestamps unless a service manager adds them."""
    if args.quiet:
        logging.captureWarnings(True)

    handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter("%(message)s" if args.daemon else "%(asctime)s: %(message)s")
    formatter.converter = time.gmtime
    formatter.default_msec_format = None
    handler.setFormatter(formatter)

    package_logger = logging.getLogger("newsdedup")
    package_logger.handlers = [handler]
    if args.debug:
        package_logger.setLevel(logging.DEBUG)
    elif args.verbose or args.dry_run:
        package_logger.setLevel(logging.INFO)
    else:
        package_logger.setLevel(logging.WARNING)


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
        help="Also show every checked article",
    )
    parser.add_argument("-D", "--daemon", action="store_true", help="Run in daemon mode")
    parser.add_argument("-q", "--quiet", action="store_true", help="Suppress SSL warnings")
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Show the duplicates that are found"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be marked as duplicates without making changes",
    )
    args = parser.parse_args()

    setup_logging(args)
    logger.info("Starting newsdedup...")
    configuration = read_configuration(args.configFile)
    rss_api = init_backend(configuration)
    logger.info("Connected to Miniflux")

    try:
        complete = run(rss_api, args, configuration)
    except KeyboardInterrupt:
        sys.exit(0)
    if not complete:
        sys.exit(1)
