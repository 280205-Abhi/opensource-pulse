"""
fetch_repos.py  -  OpenSource Pulse: GitHub Repo Health Radar

Fetches ~800 public GitHub repos (metadata only) using STRATIFIED search
queries, so the sample has thriving, dormant AND archived repos.

Setup:
    pip install requests python-dotenv
    create a .env file with:  GITHUB_TOKEN=your_token_here

Run:
    python fetch_repos.py
Output:
    data/raw/repos.json
"""

import json
import os
import random
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

try:  # optional: load GITHUB_TOKEN from a .env file
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ----------------------------- CONFIG ------------------------------------ #
TOKEN = os.getenv("GITHUB_TOKEN")
API_URL = "https://api.github.com/search/repositories"

LANGUAGES = ["Python", "JavaScript", "TypeScript", "Java",
             "Go", "Rust", "C++", "PHP"]
STAR_BUCKETS = ["20..50", "50..100", "100..250", "250..500",
                "500..1000", "1000..2500", "2500..5000", "5000..10000"]

PER_CELL = 5          # repos requested per (language x stars x activity) cell
TARGET = 800           # final number of repos to keep
MAX_RANDOM_PAGE = 5    # pick a random page 1..5 inside each cell (less biased)
SLEEP = 2.5 if TOKEN else 7.0   # seconds between calls (search limit: 30/min with token, 10/min without)
SEED = 42

OUT_FILE = Path("data/raw/repos.json")
# -------------------------------------------------------------------------- #


def build_strata(today):
    """Activity groups: recently active, long dormant, and archived."""
    active_cut = (today - timedelta(days=90)).strftime("%Y-%m-%d")
    dormant_cut = (today - timedelta(days=365)).strftime("%Y-%m-%d")
    return {
        "active": f"pushed:>={active_cut} archived:false",
        "dormant": f"pushed:<{dormant_cut} archived:false",
        "archived": "archived:true",
    }


def make_session():
    s = requests.Session()
    s.headers.update({
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "OpenSourcePulse/1.0 (fetch_repos.py)",
    })
    if TOKEN:
        s.headers["Authorization"] = f"Bearer {TOKEN}"
    return s


def search(session, query, page):
    """One search call with simple rate-limit handling. Returns list of items."""
    params = {
        "q": query,
        "sort": "stars",
        "order": "desc",
        "per_page": PER_CELL,
        "page": page,
    }
    for _ in range(3):
        r = session.get(API_URL, params=params, timeout=30)
        if r.status_code == 200:
            return r.json().get("items", [])
        if r.status_code in (403, 429):  # rate limited -> wait and retry
            reset = int(r.headers.get("x-ratelimit-reset", 0))
            wait = min(max(reset - time.time(), 5), 120) if reset else 30
            print(f"  rate limited, sleeping {wait:.0f}s ...")
            time.sleep(wait + 1)
            continue
        print(f"  error {r.status_code}: {r.text[:120]}")
        break
    return []


def extract(item, stratum, snapshot_date):
    """Keep only the metadata fields we need."""
    lic = item.get("license") or {}
    owner = item.get("owner") or {}
    return {
        "repo_id": item["id"],            # numeric id: stable even if repo is renamed
        "full_name": item["full_name"],
        "owner_type": owner.get("type"),  # User / Organization
        "html_url": item["html_url"],
        "description": item.get("description"),
        "language": item.get("language"),
        "stars": item["stargazers_count"],
        "forks": item["forks_count"],
        "open_issues": item["open_issues_count"],
        "size_kb": item["size"],
        "created_at": item["created_at"],
        "pushed_at": item["pushed_at"],
        "archived": item["archived"],
        "license": lic.get("spdx_id"),
        "topics": item.get("topics", []),
        "has_issues": item.get("has_issues"),
        "stratum": stratum,               # which sampling group it came from
        "snapshot_date": snapshot_date,   # lets us add monthly snapshots later
    }


def main():
    random.seed(SEED)
    now = datetime.now(timezone.utc)
    snapshot_date = now.strftime("%Y-%m-%d")
    strata = build_strata(now)
    session = make_session()

    if not TOKEN:
        print("WARNING: no GITHUB_TOKEN found. Running unauthenticated (slow, 10 req/min).")

    repos = {}  # repo_id -> record (dict also removes duplicates)
    cells = [(lang, stars, name, extra)
             for lang in LANGUAGES
             for stars in STAR_BUCKETS
             for name, extra in strata.items()]

    for i, (lang, stars, name, extra) in enumerate(cells, 1):
        query = f"language:{lang} stars:{stars} fork:false {extra}"
        page = random.randint(1, MAX_RANDOM_PAGE)
        items = search(session, query, page)
        if not items and page != 1:          # random page was empty -> fall back to page 1
            time.sleep(SLEEP)
            items = search(session, query, 1)

        new = 0
        for it in items:
            if it["id"] not in repos:
                repos[it["id"]] = extract(it, name, snapshot_date)
                new += 1
        print(f"[{i}/{len(cells)}] {lang:<10} {stars:<10} {name:<9} -> +{new} (total {len(repos)})")
        time.sleep(SLEEP)

    data = list(repos.values())
    if len(data) > TARGET:                    # trim to target with a reproducible random sample
        data = random.sample(data, TARGET)

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")

    print(f"\nSaved {len(data)} repos -> {OUT_FILE}")
    print("By stratum:", dict(Counter(r["stratum"] for r in data)))
    print("By language:", dict(Counter(r["language"] for r in data)))
    print("By owner type:", dict(Counter(r["owner_type"] for r in data)))


if __name__ == "__main__":
    main()