"""Configuration and state files."""

import logging
import sys
import tomllib
from pathlib import Path

logger = logging.getLogger(__name__)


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
        logger.warning("Could not save state: %s", e)


def parse_feed_ids(value):
    """Return feed IDs, given as a list or a comma-separated string, as a set of strings."""
    if isinstance(value, str):
        value = value.split(",")
    return {str(item).strip() for item in value} - {""}
