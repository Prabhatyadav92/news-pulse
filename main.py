"""
main.py — News Pulse scraper pipeline entry point.

Usage:
    python main.py              # run full pipeline
    python main.py --dry-run    # ingest + cluster but skip DB writes (prints JSON)
    python main.py --cluster-only  # skip ingest; re-cluster articles already in DB

Pipeline:
    1. Ingest RSS feeds       (ingest.py)
    2. Upsert new articles    (storage.py)
    3. Load all articles      (storage.py)  ← includes prior runs
    4. Cluster all articles   (cluster.py)
    5. Persist clusters       (storage.py)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import datetime, timezone

import config
import ingest
import storage
import cluster as clusterer


# ── Logging setup ─────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("main")


def _json_serialiser(obj):
    """JSON serialiser for datetime objects."""
    if isinstance(obj, datetime):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj)} is not JSON serialisable")


def run_pipeline(dry_run: bool = False, cluster_only: bool = False) -> dict:
    """
    Execute the full scrape → store → cluster → persist pipeline.
    Returns a summary dict (also written to stdout on --dry-run).
    """
    start = datetime.now(timezone.utc)
    summary: dict = {
        "started_at": start.isoformat(),
        "dry_run": dry_run,
        "cluster_only": cluster_only,
    }

    # ── Step 1: Ingest ────────────────────────────────────────────────────────
    if not cluster_only:
        logger.info("── Step 1: Ingesting RSS feeds ──────────────────────────")
        feeds    = config.get_feeds()
        articles = ingest.ingest_feeds(feeds)
        summary["articles_fetched"] = len(articles)
        logger.info("Fetched %d articles total", len(articles))
    else:
        articles = []
        summary["articles_fetched"] = 0
        logger.info("── Step 1: Skipped (--cluster-only) ─────────────────────")

    # ── Step 2: Persist new articles ──────────────────────────────────────────
    if not dry_run and not cluster_only:
        logger.info("── Step 2: Persisting articles ──────────────────────────")
        storage.ensure_indexes()
        inserted, skipped = storage.upsert_articles(articles)
        summary["articles_inserted"] = inserted
        summary["articles_skipped"]  = skipped
    else:
        summary["articles_inserted"] = 0
        summary["articles_skipped"]  = 0
        logger.info("── Step 2: Skipped (dry-run or cluster-only) ────────────")

    # ── Step 3: Load all articles for clustering ──────────────────────────────
    logger.info("── Step 3: Loading articles for clustering ───────────────")
    if dry_run:
        # Use freshly fetched articles (not yet in DB)
        all_articles = articles
    else:
        all_articles = storage.load_unclustered_articles()

    logger.info("Clustering %d total articles", len(all_articles))
    summary["articles_for_clustering"] = len(all_articles)

    # ── Step 4: Cluster ───────────────────────────────────────────────────────
    logger.info("── Step 4: Clustering ───────────────────────────────────")
    clusters = clusterer.cluster_articles(all_articles)
    summary["clusters_generated"] = len(clusters)

    # ── Step 5: Persist clusters ──────────────────────────────────────────────
    if not dry_run:
        logger.info("── Step 5: Persisting clusters ──────────────────────────")
        storage.save_clusters(clusters)
        summary["clusters_saved"] = len(clusters)
    else:
        summary["clusters_saved"] = 0
        logger.info("── Step 5: Skipped (dry-run) ────────────────────────────")
        # Print clusters as JSON for inspection
        print(json.dumps(clusters, default=_json_serialiser, indent=2))

    # ── Done ──────────────────────────────────────────────────────────────────
    end = datetime.now(timezone.utc)
    summary["finished_at"]   = end.isoformat()
    summary["duration_secs"] = (end - start).total_seconds()

    logger.info(
        "Pipeline complete in %.1fs — %d clusters from %d articles",
        summary["duration_secs"],
        summary["clusters_generated"],
        summary["articles_for_clustering"],
    )
    return summary


def main():
    parser = argparse.ArgumentParser(description="News Pulse scraper pipeline")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Ingest and cluster but do not write to MongoDB; print results as JSON",
    )
    parser.add_argument(
        "--cluster-only",
        action="store_true",
        help="Skip ingestion; re-cluster articles already in the database",
    )
    args = parser.parse_args()

    try:
        summary = run_pipeline(dry_run=args.dry_run, cluster_only=args.cluster_only)
        logger.info("Summary: %s", json.dumps(summary, indent=2, default=_json_serialiser))
        sys.exit(0)
    except Exception as exc:
        logger.exception("Pipeline failed: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
