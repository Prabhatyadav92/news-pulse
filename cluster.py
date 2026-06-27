"""
cluster.py — TF-IDF + cosine-similarity topic clustering for News Pulse.

Approach (Option B from the brief):
  1. Build a TF-IDF matrix over each article's title + summary + body.
  2. Compute pairwise cosine similarity.
  3. Group articles into clusters using a simple connected-components
     algorithm: if sim(A, B) >= SIMILARITY_THRESHOLD, A and B belong to
     the same cluster.  This avoids choosing a fixed K (KMeans) and
     doesn't require density estimates (DBSCAN), which is appropriate
     when the corpus size is small and changes with every run.
  4. Auto-label each cluster with the top-3 TF-IDF terms that best
     distinguish it from the rest of the corpus.

Limitation (noted in README):
  Connected-components with a fixed threshold can chain unrelated articles
  if they share an intermediate "bridge" article.  A stricter approach
  (e.g. single-linkage with a tighter threshold or DBSCAN) would reduce
  this.  For the corpus sizes typical of 3-4 RSS feeds (~50-200 articles)
  this is acceptable.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import timezone
from typing import Optional

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

import config

logger = logging.getLogger(__name__)


# ── Text preparation ──────────────────────────────────────────────────────────

def _article_text(article: dict) -> str:
    """
    Concatenate title + summary + body for vectorisation.
    Title is repeated to give it slightly more weight.
    """
    parts = [
        article.get("title", "") * 2,      # double weight on headline
        article.get("summary", ""),
        article.get("body", "") or "",
    ]
    return " ".join(p for p in parts if p).strip()


# ── Connected-components grouping ─────────────────────────────────────────────

def _connected_components(n: int, pairs: list[tuple[int, int]]) -> list[list[int]]:
    """
    Union-Find over article indices.
    Returns a list of lists, each list being a group of indices.
    """
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for a, b in pairs:
        union(a, b)

    groups: dict[int, list[int]] = {}
    for i in range(n):
        root = find(i)
        groups.setdefault(root, []).append(i)

    return list(groups.values())


# ── Cluster labelling ─────────────────────────────────────────────────────────

def _label_cluster(
    indices: list[int],
    tfidf_matrix,
    feature_names: list[str],
    top_n: int = 3,
) -> str:
    """
    Sum TF-IDF scores for documents in this cluster, return top_n terms.
    """
    cluster_vec = np.asarray(tfidf_matrix[indices].sum(axis=0)).flatten()
    top_idxs    = cluster_vec.argsort()[::-1][:top_n]
    terms       = [feature_names[i] for i in top_idxs if cluster_vec[i] > 0]
    return " · ".join(terms) if terms else "General"


# ── Public API ─────────────────────────────────────────────────────────────────

def cluster_articles(articles: list[dict]) -> list[dict]:
    """
    Given a list of article dicts, return a list of cluster dicts.

    Each cluster dict:
        _id          str   deterministic hash of sorted article ids
        label        str   auto-generated topic label
        article_ids  list  article _ids in this cluster
        article_count int
        earliest_at  datetime
        latest_at    datetime
        sources      list  unique source names in this cluster
    """
    if not articles:
        logger.warning("No articles to cluster")
        return []

    texts = [_article_text(a) for a in articles]

    # Guard: if all texts are empty the vectoriser will raise
    if all(t.strip() == "" for t in texts):
        logger.error("All article texts are empty — cannot cluster")
        return []

    # ── 1. TF-IDF vectorisation ───────────────────────────────────────────────
    vectoriser = TfidfVectorizer(
        max_features=config.TFIDF_MAX_FEATURES,
        ngram_range=config.TFIDF_NGRAM_RANGE,
        min_df=config.TFIDF_MIN_DF,
        stop_words="english",
        sublinear_tf=True,           # log-normalise term freq
    )
    try:
        tfidf_matrix = vectoriser.fit_transform(texts)
    except ValueError as exc:
        logger.error("TF-IDF failed: %s", exc)
        return []

    feature_names = vectoriser.get_feature_names_out().tolist()
    logger.info("TF-IDF matrix: %s, vocab size: %d", tfidf_matrix.shape, len(feature_names))

    # ── 2. Pairwise cosine similarity ─────────────────────────────────────────
    sim_matrix = cosine_similarity(tfidf_matrix)

    # ── 3. Collect similar pairs ──────────────────────────────────────────────
    n = len(articles)
    similar_pairs: list[tuple[int, int]] = []
    for i in range(n):
        for j in range(i + 1, n):
            if sim_matrix[i, j] >= config.SIMILARITY_THRESHOLD:
                similar_pairs.append((i, j))

    logger.info(
        "Found %d similar pairs at threshold %.2f",
        len(similar_pairs),
        config.SIMILARITY_THRESHOLD,
    )

    # ── 4. Group into connected components ────────────────────────────────────
    components = _connected_components(n, similar_pairs)

    # ── 5. Build cluster documents ────────────────────────────────────────────
    clusters: list[dict] = []
    singleton_count = 0

    for component in components:
        if len(component) < config.MIN_CLUSTER_SIZE:
            singleton_count += 1
            continue

        member_articles = [articles[i] for i in component]
        article_ids     = [a["_id"] for a in member_articles]
        timestamps      = [
            a["published_at"] for a in member_articles if a.get("published_at")
        ]

        # Ensure all timestamps are UTC-aware for comparison
        aware_ts = []
        for ts in timestamps:
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=timezone.utc)
            aware_ts.append(ts)

        earliest = min(aware_ts) if aware_ts else None
        latest   = max(aware_ts) if aware_ts else None

        label       = _label_cluster(component, tfidf_matrix, feature_names)
        cluster_id  = hashlib.sha1(
            "|".join(sorted(article_ids)).encode()
        ).hexdigest()

        clusters.append({
            "_id":           cluster_id,
            "label":         label,
            "article_ids":   article_ids,
            "article_count": len(article_ids),
            "earliest_at":   earliest,
            "latest_at":     latest,
            "sources":       list({a["source"] for a in member_articles}),
        })

    logger.info(
        "Clustering done — %d clusters, %d singletons discarded",
        len(clusters),
        singleton_count,
    )

    # Sort clusters by latest activity descending
    clusters.sort(key=lambda c: c["latest_at"] or c["earliest_at"] or 0, reverse=True)

    return clusters
