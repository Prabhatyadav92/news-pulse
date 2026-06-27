"""
tests/test_scraper.py — unit tests for News Pulse scraper.

Run with:  pytest scraper/tests/ -v
"""

from __future__ import annotations

import sys
import os

# Make parent importable without install
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest

from cluster import cluster_articles, _connected_components, _article_text
from ingest import _normalise_date, _extract_summary, _article_id


# ── _normalise_date ──────────────────────────────────────────────────────────

class FakeEntry:
    """Minimal feedparser entry stub."""
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)


def test_normalise_date_published_parsed():
    entry = FakeEntry(published_parsed=(2024, 6, 1, 12, 0, 0, 0, 0, 0))
    dt, approx = _normalise_date(entry)
    assert dt.year == 2024
    assert dt.month == 6
    assert approx is False


def test_normalise_date_fallback_to_now():
    entry = FakeEntry()  # no date attributes
    before = datetime.now(timezone.utc)
    dt, approx = _normalise_date(entry)
    after  = datetime.now(timezone.utc)
    assert before <= dt <= after
    assert approx is True


# ── _extract_summary ─────────────────────────────────────────────────────────

def test_extract_summary_content_field():
    entry = FakeEntry(content=[{"value": "Full content here"}])
    assert _extract_summary(entry) == "Full content here"


def test_extract_summary_falls_back_to_summary():
    entry = FakeEntry(summary="Short summary")
    assert _extract_summary(entry) == "Short summary"


def test_extract_summary_falls_back_to_title():
    entry = FakeEntry(title="Just a title")
    assert _extract_summary(entry) == "Just a title"


# ── _article_id ──────────────────────────────────────────────────────────────

def test_article_id_is_stable():
    url = "https://example.com/article/1"
    assert _article_id(url) == _article_id(url)


def test_article_id_differs_for_different_urls():
    assert _article_id("https://a.com/1") != _article_id("https://a.com/2")


# ── _connected_components ────────────────────────────────────────────────────

def test_connected_components_no_edges():
    groups = _connected_components(3, [])
    # 3 singletons
    assert len(groups) == 3
    assert all(len(g) == 1 for g in groups)


def test_connected_components_fully_connected():
    groups = _connected_components(3, [(0, 1), (1, 2)])
    assert len(groups) == 1
    assert sorted(groups[0]) == [0, 1, 2]


def test_connected_components_two_separate_groups():
    groups = _connected_components(4, [(0, 1), (2, 3)])
    assert len(groups) == 2
    sizes = sorted(len(g) for g in groups)
    assert sizes == [2, 2]


# ── cluster_articles ─────────────────────────────────────────────────────────

def _make_article(idx: int, title: str, body: str = "") -> dict:
    return {
        "_id": f"id{idx}",
        "title": title,
        "summary": body,
        "body": body,
        "source": "Test Source",
        "published_at": datetime(2024, 1, idx + 1, tzinfo=timezone.utc),
    }


POLITICS_ARTICLES = [
    _make_article(0, "Senate votes on new election bill amid fierce debate",
                  "US senators debated the election bill with concerns over voter rights."),
    _make_article(1, "Election bill passes Senate with bipartisan support",
                  "The election bill cleared the Senate after hours of voting debate."),
    _make_article(2, "Senators clash over election bill provisions",
                  "A fierce debate erupted in the Senate over the election reform bill."),
]

TECH_ARTICLES = [
    _make_article(3, "AI startup raises $500 million in funding round",
                  "A leading AI company secured massive venture capital investment."),
    _make_article(4, "Tech investors pour money into AI startups",
                  "AI startups are attracting record venture funding from investors."),
]


def test_cluster_articles_groups_related_articles():
    articles = POLITICS_ARTICLES + TECH_ARTICLES
    clusters = cluster_articles(articles)

    assert len(clusters) >= 1
    # At least one cluster should contain multiple articles
    assert any(c["article_count"] >= 2 for c in clusters)


def test_cluster_articles_returns_correct_fields():
    clusters = cluster_articles(POLITICS_ARTICLES)
    for c in clusters:
        assert "_id" in c
        assert "label" in c
        assert "article_ids" in c
        assert "article_count" in c
        assert "earliest_at" in c
        assert "latest_at" in c
        assert "sources" in c


def test_cluster_articles_empty_input():
    clusters = cluster_articles([])
    assert clusters == []


def test_cluster_articles_label_is_nonempty():
    clusters = cluster_articles(POLITICS_ARTICLES)
    for c in clusters:
        assert c["label"].strip() != ""


def test_cluster_earliest_before_latest():
    clusters = cluster_articles(POLITICS_ARTICLES + TECH_ARTICLES)
    for c in clusters:
        if c["earliest_at"] and c["latest_at"]:
            assert c["earliest_at"] <= c["latest_at"]
