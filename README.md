# OpenSource Pulse

**Which open-source projects are thriving, and which have quietly died?**

OpenSource Pulse collects metadata for 800 public GitHub repositories, gives each one a **health score (0-100)**, compares programming languages, and prepares clean tables for a **Power BI dashboard**.

`Python` · `pandas` · `GitHub REST API` · `Jupyter` · `Power BI (DAX)`

---

## Project status

| Part | Status |
|---|---|
| Data collection (GitHub Search API, stratified sampling) | Done |
| Cleaning, feature engineering, health score, validation (notebook) | Done |
| Export of Power BI-ready tables | Done |
| Power BI dashboard | In progress |
| Web app (`frontend/`) | Scaffolded; full build once data flows in continuously |
| Scheduled pipeline and SQL database | Future scope |

---

## Key findings

*(Snapshot taken 2026-11-14 on a stratified sample of 800 repos. See [Limitations](#limitations).)*

1. **The health score separates alive from dead repos without being told which is which.** Average raw score: active repos **73.4**, archived **36.1**, dormant **32.1**. The score never saw the column that says how a repo was sampled.
2. **Silence is what drags a repo down, not the archived flag.** Dormant repos (not archived, just untouched for over a year) score about as low as archived ones.
3. **Among active repos, language barely matters.** Median health ranges only from 70.7 (Java) to 77.0 (PHP). Whether a repo is maintained says far more than which language it uses.
4. **Rust and TypeScript repos in this sample are the youngest, Java and PHP the oldest.** Median creation year is 2021 for Rust and TypeScript and 2015 for Java and PHP.
5. **Newer ecosystems show stronger license habits.** 88% of Rust, 87% of Go and 83% of TypeScript repos carry a clear license, against 65% for Java, 68% for PHP and 69% for Python.

<!-- Add Power BI screenshots here, e.g. ![Overview](screenshots/overview.png) -->

---

## How it works

```
GitHub Search API  →  fetch_repos.py  →  repos.json  →  analysis notebook  →  4 CSV tables  →  Power BI
   (source)            (collect)         (raw data)     (clean, score,          (data/processed)   (dashboard)
                                                          analyse)
```

### 1. Data collection (`api/fetch_repos.py`)

The script calls GitHub's Search API and stores a metadata "profile card" for each repo. It reads public data only, so the token needs **no permissions**; it only raises the rate limit.

The sample is **stratified, not random**. If you only fetch popular repos, every repo looks healthy and a health score has nothing to separate. So the script runs 192 searches, one for every combination of:

| Dimension | Values |
|---|---|
| Language (8) | Python, JavaScript, TypeScript, Java, Go, Rust, C++, PHP |
| Star range (8) | 20-50, 50-100, 100-250, 250-500, 500-1K, 1K-2.5K, 2.5K-5K, 5K-10K |
| Activity group (3) | **active** (pushed in last 90 days), **dormant** (no push for over a year), **archived** |

Forks are excluded. A random result page is picked within each search to reduce top-of-list bias. The result is 800 unique repos, each with its `repo_id` and `snapshot_date`.

> **Lesson learned:** a first version sorted by stars and read only the top results, which clustered the sample at the top edge of each star range. Checking the star distribution caught it, and the star ranges were narrowed and re-fetched.

**Fields collected per repo:** `repo_id`, `full_name`, `owner_type`, `html_url`, `description`, `language`, `stars`, `forks`, `open_issues`, `size_kb`, `created_at`, `pushed_at`, `archived`, `license`, `topics`, `has_issues`, plus `stratum` (sampling group) and `snapshot_date`.

### 2. Cleaning

| Issue | Fix |
|---|---|
| Dates stored as text | converted to real datetimes |
| 103 missing licenses + 94 `NOASSERTION` | both treated as "no clear license" (`NONE`) |
| 30 missing descriptions, some with stray spaces | filled with empty text and stripped |
| `topics` is a list; 321 repos have none | turned into `topic_count` and `has_topics` flags |
| One repo pushed before it was created (GitHub import quirk) | kept and flagged |

### 3. Feature engineering

| Feature | Meaning |
|---|---|
| `age_years` | repo age at the snapshot date (floor of 0.25 years) |
| `days_since_push` | days of silence since the last update, the main "is it alive?" signal |
| `stars_per_year` | stars ÷ age, fairer than total stars |
| `fork_ratio` | forks ÷ stars, high means people actually use it |
| `issues_per_100_stars` | open issues relative to popularity |

All ages are measured from the snapshot date, so results do not change when the notebook is re-run later.

### 4. Health score

Five mini-scores (each 0 to 1) are weighted and added into a score out of 100.

| Part | Weight | How it is scored |
|---|---|---|
| Recency | 40 | `0.5 ** (days_since_push / 180)`: halves every 180 days of silence |
| Growth | 20 | percentile rank of `stars_per_year` |
| Backlog | 15 | percentile rank of `issues_per_100_stars`, reversed (fewer is better); repos with issues disabled get a neutral 0.5 |
| Hygiene | 15 | 0.5 for a license + 0.5 for having topics |
| Usage | 10 | percentile rank of `fork_ratio` |

Percentile rank means "the share of the 800 repos this one beats", so a few viral repos cannot distort the score.

**Archived repos** are capped at 20 and always labelled *Abandoned*.

| Score | Label |
|---|---|
| 70 and above | Thriving |
| 50-70 | Stable |
| 30-50 | At Risk |
| below 30 | Abandoned |

**Worked example**, two repos with about 1,000 stars each:

| Part (weight) | `spatie/laravel-package-tools` (updated 9 days ago) | `qzq1111/flask-restful-example` (silent 801 days) |
|---|---|---|
| Recency (40) | 0.966 → 38.6 | 0.046 → 1.8 |
| Growth (20) | 0.548 → 11.0 | 0.500 → 10.0 |
| Usage (10) | 0.550 → 5.5 | 0.786 → 7.9 |
| Backlog (15) | 0.925 → 13.9 | 0.830 → 12.5 |
| Hygiene (15) | 1.0 → 15.0 | 1.0 → 15.0 |
| **Score** | **84.0, Thriving** | **47.1, At Risk** |

Everything is similar except recency, which is why it carries the largest weight.

**Validation:** the formula never sees the sampling-group column, yet it scores active repos about 37-41 points above dormant and archived ones (see Key finding 1). The validation uses `score_raw`, before the archived cap, so the cap cannot flatter the result.

The weights and thresholds are judgment calls, not facts.

---

## Output tables (for Power BI)

The notebook exports four flat CSV files to `data/processed/`:

| File | Rows | One row per | Used for |
|---|---|---|---|
| `repos_scored.csv` | 800 | repo | main table: cards, filters, scatter, repo explorer |
| `repo_topics.csv` | 3,345 | repo + topic | topic charts (linked by `repo_id`) |
| `language_summary.csv` | 8 | language | language comparison visuals |
| `language_year_cohorts.csv` | 130 | language + creation year | age-profile visuals |

`repos_scored.csv` includes helper columns (`star_range`, `activity_band`, `created_era`, `health_label_order`, and so on) so slicers sort correctly in Power BI.

**Planned Power BI model:** `language_summary[language]` → `repos_scored[language]` and → `language_year_cohorts[language]` (one-to-many), and `repos_scored[repo_id]` ↔ `repo_topics[repo_id]` (one-to-many, both-direction filter). Measures (DAX) include average and median health score, recently active repos, % with license, and share of selected repos.

---

## Repository structure

```
opensource-pulse/
├── README.md
├── requirements.txt
├── .env.example            # GITHUB_TOKEN=your_token_here
├── .gitignore              # keeps .env out of Git
├── api/
│   └── fetch_repos.py      # stratified GitHub search → data/raw/repos.json
├── notebooks/
│   └── analysis.ipynb      # cleaning, features, health score, charts, export
├── data/
│   ├── raw/repos.json
│   └── processed/          # the 4 CSV tables
├── dashboard/
│   └── OpenSourcePulse.pbix   # (coming)
└── frontend/               # web app: scaffolded now, built out once data flows continuously
    ├── components/
    ├── pages/
    └── src/
```

---

## How to run

```bash
pip install requests python-dotenv pandas numpy matplotlib jupyter
```

1. Create a GitHub personal access token with **no scopes** and put it in a `.env` file: `GITHUB_TOKEN=your_token_here` (never commit this file).
2. Collect the data (about 8 minutes), from the project root: `python api/fetch_repos.py`
3. Open `notebooks/analysis.ipynb` and run all cells. It reads `../data/raw/repos.json` and writes the CSVs to `../data/processed/`.
4. In Power BI, use **Get Data → Text/CSV** and load the four files.

---

## Limitations

- **It is a sample, not all of GitHub.** Repos have roughly 50 to 10,000 stars, use one of 8 languages, and are not forks.
- **Stratified on purpose.** About a third each are active, dormant and archived, so the counts and shares of these groups come from the sampling design, not from GitHub itself.
- **Languages are balanced by design** (89 to 105 repos each). Counts must not be read as popularity; languages can only be compared with each other.
- **Within each star range, repos sit near the top edge** (the lowest range holds repos with about 50 stars).
- **The health score is a proxy.** It uses metadata only (no commits, contributors or issue response times), and `pushed_at` can be reset by a single trivial push.
- **Single snapshot.** There is no history yet, so growth is a lifetime average, not recent velocity.

---

## Future scope

- **Scheduled refresh:** a weekly job (for example GitHub Actions) that re-fetches the same repo panel using the same sampling method.
- **SQL storage:** a `repos` table plus an append-only `repo_snapshots` table (`repo_id`, `snapshot_date`, stars, forks, open issues, `pushed_at`, archived). `snapshot_date` and `repo_id` are already stored for this.
- **What history unlocks:** real star velocity, health score over time, and validating the score by checking whether repos scored "At Risk" later get archived.
- **Delivery:** point Power BI at the SQL database instead of CSV files, and finish the web app in `frontend/`, which will read the same data through `api/`. The `frontend/` folder is scaffolded now; the full build starts once data flows in continuously.

---

## Author

**Abhinav Dasari**, [@280205-Abhi](https://github.com/280205-Abhi)