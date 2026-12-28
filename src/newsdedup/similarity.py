"""Normalization and comparison of titles and URLs."""

from urllib.parse import urlsplit, urlunsplit

from rapidfuzz import fuzz, utils

# Besides everything that starts with utm_
TRACKING_PARAMS = {"fbclid", "gclid", "msclkid", "mc_cid", "mc_eid"}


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
