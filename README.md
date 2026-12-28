# newsdedup

<img src="assets/logo.png" alt="newsdedup icon" width="96">

[![Lint Code Base v4](https://github.com/reuteras/newsdedup/actions/workflows/linter.yml/badge.svg)](https://github.com/reuteras/newsdedup/actions/workflows/linter.yml)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

A project to deduplicate my news feed.

For a long time I've added a lot of RSS feeds and now I've ended up with a lot
of duplicate entries for big stories. With this project I aim to move duplicates
to starred and mark them as read. This might change in the future if I find a
better way to do it.

## Installation

This project uses [uv](https://docs.astral.sh/uv/) for dependency management. To install uv:

    curl -LsSf https://astral.sh/uv/install.sh | sh

Then install the project dependencies:

    uv sync

## Configuration

Create a `newsdedup.toml` file in your project directory. Use `newsdedup.toml.example` as a template:

    cp newsdedup.toml.example newsdedup.toml
    # Edit newsdedup.toml with your Miniflux settings

For **Miniflux**:

1. Generate an API token in Miniflux Settings > API Keys
2. Add to your `newsdedup.toml`:

        [miniflux]
        hostname = "https://miniflux.example.com"
        api_token = "your-api-token-here"

## Usage

### Command Line

Preview changes without marking articles (dry-run mode):

    uv run newsdedup --dry-run

Check for duplicates once and exit:

    uv run newsdedup

The exit status is 1 if the check could not be completed. Only errors are shown
by default. Add `--verbose` to show the duplicates that are found, or `--debug`
to also show every checked article.

The ID of the last checked article is saved in `.newsdedup_state` in the current
directory, and the next run continues from there. The first run checks all unread
articles, so start with `--dry-run`. Remove the file to check all unread articles
again.

Go through the starred articles and unstar them:

    uv run unstar

List feeds and their IDs, for use in the configuration:

    uv run list-feeds

### Daemon Mode (Continuous Operation)

Run newsdedup continuously with systemd:

    mkdir -p ~/.config/systemd/user/
    cp newsdedup.service.default ~/.config/systemd/user/newsdedup.service

Edit `WorkingDirectory` in the copied file, and the path to `uv` if needed. Then
enable and start the service:

    systemctl --user daemon-reload
    systemctl --user enable newsdedup.service
    systemctl --user start newsdedup.service

To watch the logs:

    journalctl -f --user-unit newsdedup

To stop the service:

    systemctl --user stop newsdedup.service

To check the service status:

    systemctl --user status newsdedup.service

## Features

### Miniflux Integration

newsdedup is designed for [Miniflux](https://miniflux.app/) - a modern, minimalist RSS reader. It uses the official Miniflux API to detect and manage duplicate articles.

### Intelligent Duplicate Detection

The duplicate detection has been significantly improved with:

1. **Multiple Similarity Algorithms**:
    - `token_sort` - Token-based sorting comparison (original)
    - `token_set` - Set-based token comparison, also matches a short title contained in a longer one
    - `partial` - Partial string matching, also matches a short title contained in a longer one
    - `jaccard` - Jaccard similarity coefficient
    - `combined` - Uses the best result of `token_sort` and `jaccard` (recommended)

2. **URL-based Deduplication**:
    - Detects duplicate articles by normalized URLs
    - Removes tracking parameters automatically
    - Can be disabled in configuration

Titles are compared without regard to case and punctuation. Only the newer of two
similar articles is marked, so one article of every story is kept.

Configure in `newsdedup.toml`:

    [newsdedup]
    similarity_method = "combined"  # token_sort, token_set, partial, jaccard or combined
    check_urls = true              # Enable URL-based deduplication
    ratio = 80                      # Similarity threshold (0-100)
    maxcount = 50                   # Latest articles to learn per feed at startup
    sleep = 60                      # Sleep time between checks in daemon mode
    learning_retry_interval = 10    # Retry feeds that could not be learned every N iterations

## Development

Run the tests, type checks and linters:

    uv run pytest
    uv run mypy .
    uv run ruff check .
    uv run ruff format .

## Links

Relevant APIs and libraries used in this project:

- [Miniflux - Official Documentation](https://miniflux.app/)
- [Miniflux - API Reference](https://miniflux.app/docs/api.html)
- [miniflux-python - Python Client Library](https://github.com/miniflux/python-client)
- [RapidFuzz - Fuzzy String Matching](https://github.com/rapidfuzz/RapidFuzz)
- [uv - Python Package Manager](https://docs.astral.sh/uv/)
