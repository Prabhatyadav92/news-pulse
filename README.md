# News Pulse

## Overview

News Pulse is a Python-based news aggregation and topic clustering system. It collects news articles from multiple RSS feeds, extracts the full article content, stores them in MongoDB, and groups similar articles into topic clusters using TF-IDF and cosine similarity.

---

## Features

* Fetches news from multiple RSS feeds
* Extracts full article content
* Handles different RSS feed formats
* Avoids duplicate articles
* Supports repeated execution (only new articles are stored)
* Groups related news articles into topics
* Stores articles and clusters in MongoDB

---

## RSS Sources

The project uses the following public RSS feeds:

* BBC News
* NPR
* Reuters
* Al Jazeera

---

## Technology Stack

* Python
* MongoDB
* Scikit-learn
* Feedparser
* BeautifulSoup / Trafilatura (for article extraction)
* PyMongo

---

## Project Structure

```text
NewsPulse/
│
├── main.py
├── config.py
├── ingest.py
├── cluster.py
├── storage.py
├── requirements.txt
└── README.md
```

---

## How It Works

### Step 1: Fetch RSS Feeds

The application downloads the latest articles from multiple RSS feeds.

### Step 2: Extract Article Content

For each article, the system extracts:

* Title
* Summary
* Full article body
* Publication date
* Source
* URL

If a page cannot be extracted, the program continues without stopping.

### Step 3: Store Articles

Articles are stored in MongoDB.

Each article uses a SHA-1 hash of its URL as the document ID, preventing duplicate storage.

### Step 4: Topic Clustering

The project uses **TF-IDF** with **Cosine Similarity**.

Process:

1. Convert article text into TF-IDF vectors.
2. Calculate cosine similarity between articles.
3. Connect articles whose similarity is above a predefined threshold.
4. Form topic clusters using connected components.
5. Generate a cluster label using the top TF-IDF terms.

Each cluster stores:

* Cluster ID
* Cluster Label
* Articles
* Published timestamps
* Sources

---

## Why TF-IDF?

TF-IDF is simple, fast, and works well for small collections of news articles.

It captures the important words in each article without requiring complex machine learning models.

---

## Parameters

Current clustering parameters:

* Similarity Threshold: 0.12
* TF-IDF Maximum Features: 5000
* N-Gram Range: (1, 2)
* Minimum Cluster Size: 2

---

## Limitation

The clustering method uses a similarity-threshold approach with connected components.

Sometimes unrelated articles can become part of the same cluster through intermediate "bridge" articles. More advanced clustering methods such as DBSCAN or hierarchical clustering could reduce this issue.

---

## Running the Project

### Install dependencies

```bash
pip install -r requirements.txt
```

### Run the pipeline

```bash
python main.py
```

### Dry Run

```bash
python main.py --dry-run
```

### Re-cluster Existing Articles

```bash
python main.py --cluster-only
```

---

## Database

MongoDB contains two collections:

### articles

Stores individual news articles.

### clusters

Stores grouped topics and the articles belonging to each cluster.

---

## Pipeline

The pipeline follows these steps:

1. Fetch RSS feeds
2. Extract article content
3. Store new articles
4. Load stored articles
5. Generate topic clusters
6. Save clusters to MongoDB

---

## Future Improvements

* Use DBSCAN or hierarchical clustering
* Improve topic labels using Named Entity Recognition (NER)
* Merge the same story reported by different news outlets
* Add sentiment analysis
* Build a real-time dashboard

---

## Author

**Prabhat Yadav**

B.Tech Computer Science Engineering
