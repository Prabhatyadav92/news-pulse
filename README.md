# News Pulse — Scraper

Python pipeline for RSS ingestion, full-body extraction, and TF-IDF topic clustering.

---

## Setup

```bash
cd scraper
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then fill in MONGODB_URI
```

---

## Running

| Command | Effect |
|---|---|
| `python main.py` | Full pipeline — fetch → store → cluster → persist |
| `python main.py --dry-run` | Fetch + cluster, print JSON, skip DB writes |
| `python main.py --cluster-only` | Skip fetch; re-cluster articles already in MongoDB |

The pipeline is **safe to re-run**.  Each article's `_id` is a SHA-1 of its URL; duplicate runs upsert with `$setOnInsert` so existing documents are never overwritten.

---

## RSS Sources

| Source | Feed URL |
|---|---|
| BBC News | `https://feeds.bbci.co.uk/news/rss.xml` |
| NPR | `https://feeds.npr.org/1001/rss.xml` |
| Reuters | `https://feeds.reuters.com/reuters/topNews` |
| Al Jazeera | `https://www.aljazeera.com/xml/rss/all.xml` |

Override via `RSS_FEEDS` env var (pipe-delimited `Name|URL` pairs, comma-separated).

---

## Topic Grouping — Approach & Parameters

**Algorithm chosen: TF-IDF + cosine similarity + connected components**

We use scikit-learn's `TfidfVectorizer` on each article's `title × 2 + summary + body`.
Title text is doubled to give headlines proportionally more weight.

Pairwise cosine similarities are computed across all articles.  Any pair with
`similarity >= SIMILARITY_THRESHOLD` (default **0.12**) is considered related.
Related pairs are grouped into clusters via union-find (connected components).

### Why 0.12?

News headlines and summaries are short — sparse TF-IDF vectors.  Empirically,
0.12 cosine similarity on headline+summary text corresponds to two articles
sharing several significant non-stopword terms about the same event.  When full
article bodies are available the similarity is naturally higher, so this
conservative floor avoids missing related articles.  Raising toward 0.20–0.25
produces tighter clusters on a large corpus.

### Why connected components instead of KMeans / DBSCAN?

- **KMeans** requires choosing K in advance.  With a live news corpus K changes
  every run; silhouette scoring adds complexity without clear gain for this use case.
- **DBSCAN** requires both `eps` and `min_samples`.  With the sparse, heterogeneous
  vocabulary of short news texts, finding stable density parameters is harder than
  a simple similarity threshold.
- **Connected components** has one tunable (the threshold), is interpretable, and
  is correct for "if A and B are about the same story, and B and C are, group all three"
  semantics.

### Cluster labelling

Each cluster is labelled with its top-3 TF-IDF terms — the terms with the highest
aggregate TF-IDF weight across all documents in the cluster.  These tend to be the
key nouns of the shared story.

---

## Known Limitation

**Connected-components chaining ("bridge" articles).**  If article A is similar to B
(election + senate), and B is similar to C (senate + budget), A and C end up in the
same cluster even if they cover different stories that happen to share the word "senate."
This is a known property of single-linkage clustering.

A mitigation would be to add a minimum *cluster-level* cohesion check (e.g. average
pairwise similarity inside a cluster must exceed a threshold), or switch to DBSCAN.
For a corpus of 50–200 articles from 3–4 feeds this is acceptable in practice.

---

## Architecture

```
scraper/
├── config.py       # All tunable parameters (threshold, feeds, DB URI)
├── ingest.py       # RSS parsing, date normalisation, full-body extraction
├── cluster.py      # TF-IDF vectorisation + cosine similarity + union-find
├── storage.py      # MongoDB upsert / load / save_clusters
├── main.py         # Pipeline orchestration + CLI
├── requirements.txt
├── .env.example
└── tests/
    └── test_scraper.py
```

---

## MongoDB Schema

**`articles` collection**
```json
{
  "_id": "<sha1-of-url>",
  "url": "https://...",
  "title": "...",
  "summary": "...",        // RSS summary/description
  "body": "...",           // full article text (null if extraction failed)
  "body_extracted": true,
  "source": "BBC News",
  "published_at": "<ISODate>",
  "date_approximate": false,
  "cluster_id": "<cluster-sha1>"
}
```

**`clusters` collection**
```json
{
  "_id": "<sha1-of-sorted-article-ids>",
  "label": "election · senate · debate",
  "article_ids": ["<sha1>", ...],
  "article_count": 4,
  "earliest_at": "<ISODate>",
  "latest_at": "<ISODate>",
  "sources": ["BBC News", "NPR"]
}
```
