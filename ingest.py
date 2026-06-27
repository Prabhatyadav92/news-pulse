"""
ingest.py — RSS feed ingestion for News Pulse.

Responsibilities:
  1. Parse multiple RSS/Atom feeds (tolerates structural differences).
  2. Normalise every entry into a consistent Article schema.
  3. Attempt to fetch & extract the full article body via trafilatura.
  4. Return a list of Article dicts ready for dedup + clustering.

Assumptions (noted in README):
  - pubDate missing → we fall back to the current UTC time so the article
    still enters the pipeline; callers can filter by a `date_approximate`
    flag if needed.
  - Full-body extraction failure is silent — the article is kept with its
    RSS summary only; `body_extracted` flag is set to False.
"""

from __future__ import annotations

import hashlib
import logging
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Optional

import feedparser
import requests
import trafilatura

import config

logger = logging.getLogger(__name__)


# ── Internal helpers ──────────────────────────────────────────────────────────

def _normalise_date(entry: feedparser.FeedParserDict) -> tuple[datetime, bool]:
    """
    Extract a UTC datetime from a feed entry.
    Returns (datetime, is_approximate).
    Tries: published_parsed → updated_parsed → published (raw string) → now().
    """
    # feedparser pre-parses these into time.struct_time tuples
    for attr in ("published_parsed", "updated_parsed"):
        ts = getattr(entry, attr, None)
        if ts:
            try:
                return datetime(*ts[:6], tzinfo=timezone.utc), False
            except Exception:
                pass

    # Some feeds provide a raw RFC-2822 string that feedparser didn't parse
    for attr in ("published", "updated"):
        raw = getattr(entry, attr, None)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                return dt.astimezone(timezone.utc).replace(tzinfo=timezone.utc), False
            except Exception:
                pass

    return datetime.now(timezone.utc), True


def _extract_summary(entry: feedparser.FeedParserDict) -> str:
    """
    Different feeds use different field names for the short description.
    Priority: content[0].value > summary > description > title
    """
    # content is a list of dicts with 'value' keys
    content = getattr(entry, "content", [])
    if content:
        return content[0].get("value", "")

    for attr in ("summary", "description"):
        val = getattr(entry, attr, None)
        if val:
            return val

    return getattr(entry, "title", "")


def _article_id(url: str) -> str:
    """Stable, URL-derived ID used for deduplication in MongoDB."""
    return hashlib.sha1(url.encode()).hexdigest()


def _fetch_full_body(url: str) -> Optional[str]:
    """
    Download the article page and extract main body text with trafilatura.
    Returns None (gracefully) on any failure.
    """
    for attempt in range(config.FETCH_MAX_RETRIES + 1):
        try:
            resp = requests.get(
                url,
                timeout=config.FETCH_TIMEOUT,
                headers=config.REQUEST_HEADERS,
                allow_redirects=True,
            )
            resp.raise_for_status()
            text = trafilatura.extract(
                resp.text,
                include_comments=False,
                include_tables=False,
                no_fallback=False,
            )
            return text  # may be None if trafilatura found nothing
        except requests.RequestException as exc:
            logger.debug("Fetch attempt %d failed for %s: %s", attempt + 1, url, exc)
            if attempt < config.FETCH_MAX_RETRIES:
                time.sleep(1)
    return None


# ── Public API ─────────────────────────────────────────────────────────────────

def ingest_feeds(feeds: list[dict] | None = None) -> list[dict]:
    """
    Parse all configured RSS feeds and return a list of normalised Article dicts.

    Each article dict has:
        _id             str     SHA1 of the canonical URL (used as Mongo _id)
        url             str
        title           str
        summary         str     RSS summary / description
        body            str|None  Full article text (may be None)
        body_extracted  bool
        source          str     Feed name (e.g. "BBC News")
        published_at    datetime UTC
        date_approximate bool   True if we had to fall back to now()
        cluster_id      None    Filled in by clustering step
    """
    if feeds is None:
        feeds = config.get_feeds()

    articles: list[dict] = []

    for feed_meta in feeds:
        name = feed_meta["name"]
        url  = feed_meta["url"]
        logger.info("Fetching feed: %s (%s)", name, url)

        parsed = feedparser.parse(url)

        if parsed.bozo and not parsed.entries:
            logger.warning("Feed %s failed to parse: %s", name, parsed.bozo_exception)
            continue

        logger.info("  → %d entries", len(parsed.entries))

        for entry in parsed.entries:
            link = getattr(entry, "link", None)
            title = getattr(entry, "title", "").strip()

            if not link or not title:
                continue  # skip malformed entries

            pub_dt, approx = _normalise_date(entry)
            summary        = _extract_summary(entry)
            article_id     = _article_id(link)

            # Full body extraction — failures are silent
            body = _fetch_full_body(link)

            articles.append({
                "_id":             article_id,
                "url":             link,
                "title":           title,
                "summary":         summary,
                "body":            body,
                "body_extracted":  body is not None,
                "source":          name,
                "published_at":    pub_dt,
                "date_approximate": approx,
                "cluster_id":      None,
            })

    logger.info("Ingestion complete — %d articles collected", len(articles))
    return articles
