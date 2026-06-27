"""
storage.py — MongoDB persistence for News Pulse.

Collections:
  articles  — one document per article (_id = SHA1 of URL)
  clusters  — one document per topic cluster

Deduplication strategy:
  upsert on _id (SHA1 URL hash).  If the same article is fetched on a
  second run the document is NOT overwritten — only new articles are
  inserted.  This means the pipeline is safe to re-run as a cron job.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from pymongo import MongoClient, UpdateOne
from pymongo.errors import BulkWriteError

import config

logger = logging.getLogger(__name__)

_client: Optional[MongoClient] = None


def get_db():
    global _client
    if _client is None:
        _client = MongoClient(config.MONGODB_URI)
    return _client[config.MONGODB_DB]


def ensure_indexes():
    """Create indexes on first run — idempotent."""
    db = get_db()
    db.articles.create_index("cluster_id")
    db.articles.create_index("published_at")
    db.articles.create_index("source")
    db.clusters.create_index("label")
    logger.info("Indexes ensured")


def get_existing_ids() -> set[str]:
    """Return the set of article _ids already in the database."""
    db = get_db()
    return {doc["_id"] for doc in db.articles.find({}, {"_id": 1})}


def upsert_articles(articles: list[dict]) -> tuple[int, int]:
    """
    Insert new articles; skip ones that already exist.
    Returns (inserted_count, skipped_count).
    """
    db = get_db()
    existing = get_existing_ids()

    new_articles = [a for a in articles if a["_id"] not in existing]
    skipped = len(articles) - len(new_articles)

    if not new_articles:
        logger.info("No new articles — all %d already stored", skipped)
        return 0, skipped

    # Use ordered=False so one bad doc doesn't abort the batch
    ops = [
        UpdateOne({"_id": a["_id"]}, {"$setOnInsert": a}, upsert=True)
        for a in new_articles
    ]
    try:
        result = db.articles.bulk_write(ops, ordered=False)
        inserted = result.upserted_count
    except BulkWriteError as bwe:
        inserted = bwe.details.get("nUpserted", 0)
        logger.warning("BulkWriteError — some docs may have been skipped: %s", bwe.details)

    logger.info("Stored %d new articles (%d skipped as duplicates)", inserted, skipped)
    return inserted, skipped


def save_clusters(clusters: list[dict]) -> int:
    """
    Replace the clusters collection and update each article's cluster_id.
    Returns the number of clusters saved.
    """
    db = get_db()

    if not clusters:
        logger.warning("No clusters to save")
        return 0

    # ── 1. Replace cluster documents ──────────────────────────────────────────
    db.clusters.drop()
    db.clusters.insert_many(clusters)
    logger.info("Saved %d clusters", len(clusters))

    # ── 2. Back-fill cluster_id onto each article ─────────────────────────────
    article_ops = []
    for cluster in clusters:
        for article_id in cluster.get("article_ids", []):
            article_ops.append(
                UpdateOne(
                    {"_id": article_id},
                    {"$set": {"cluster_id": cluster["_id"]}},
                )
            )

    if article_ops:
        db.articles.bulk_write(article_ops, ordered=False)
        logger.info("Updated cluster_id on %d articles", len(article_ops))

    return len(clusters)


def load_unclustered_articles() -> list[dict]:
    """
    Load all articles from the database for (re-)clustering.
    Includes articles from previous runs so clusters are always global.
    """
    db = get_db()
    return list(db.articles.find({}))
