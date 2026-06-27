"""
config.py — centralised settings for News Pulse scraper.
All tuneable parameters live here so README references are exact.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# ── Database ──────────────────────────────────────────────────────────────────
MONGODB_URI = os.getenv("MONGODB_URI", "mongodb+srv://prabhatyadavstw2005_db_user:1jELV1nuHt9sj14a@resume.pst4yph.mongodb.net/?appName=resume")
MONGODB_DB  = os.getenv("MONGODB_DB", "newspulse")

# ── RSS sources ───────────────────────────────────────────────────────────────
# Three reputable public feeds.  Override via RSS_FEEDS env var (comma-separated).
DEFAULT_FEEDS = [
    {
        "name": "BBC News",
        "url": "https://feeds.bbci.co.uk/news/rss.xml",
    },
    {
        "name": "NPR",
        "url": "https://feeds.npr.org/1001/rss.xml",
    },
    {
        "name": "Reuters",
        "url": "https://feeds.reuters.com/reuters/topNews",
    },
    {
        "name": "Al Jazeera",
        "url": "https://www.aljazeera.com/xml/rss/all.xml",
    },
]

def get_feeds():
    env_feeds = os.getenv("RSS_FEEDS", "")
    if env_feeds:
        # Caller can pass pipe-delimited "Name|URL,Name|URL" pairs
        results = []
        for pair in env_feeds.split(","):
            parts = pair.strip().split("|")
            if len(parts) == 2:
                results.append({"name": parts[0], "url": parts[1]})
        if results:
            return results
    return DEFAULT_FEEDS

# ── TF-IDF / clustering ───────────────────────────────────────────────────────
# Cosine-similarity threshold: article pairs with similarity >= this value
# are considered related and merged into the same cluster.
# 0.12 is calibrated for short headline+summary texts (typical when full
# body extraction fails).  When full article bodies are available the
# effective similarity is higher, so this conservative floor avoids missing
# related articles.  Raise toward 0.20-0.25 for tighter clusters if you
# observe over-merging on a large corpus.
SIMILARITY_THRESHOLD = 0.12

# Minimum cluster size to persist (singleton "clusters" are usually noise)
MIN_CLUSTER_SIZE = 2

# TF-IDF vectoriser settings
TFIDF_MAX_FEATURES = 5_000   # vocabulary cap
TFIDF_NGRAM_RANGE  = (1, 2)  # unigrams + bigrams
TFIDF_MIN_DF       = 1       # min doc freq (low because corpus is small)

# ── HTTP fetch ────────────────────────────────────────────────────────────────
FETCH_TIMEOUT     = 10        # seconds per article page fetch
FETCH_MAX_RETRIES = 2
REQUEST_HEADERS   = {
    "User-Agent": (
        "Mozilla/5.0 (compatible; NewsPulseScraper/1.0; "
        "+https://github.com/your-org/news-pulse)"
    )
}
