# USAngling social media pipeline

Loads Meta Business Suite exports into one SQLite database (`data/usangling.db`).

## Run

```
pip install pandas
python src/ingest.py
```

The database is rebuilt from scratch on every run. File types are detected from the
header row, so Meta's export filenames can stay as they are. Re-uploaded copies of
the same file are skipped by content hash.

## Adding new exports (Carp Squad, Ice Fishing, Street Fishing, daily follower data)

1. Drop the CSVs into `data/raw/`. Overlapping date ranges are fine: a post that appears
   twice keeps the row from the export that ends latest.
2. Add or update the page in `config/accounts.csv` (team name, `is_managed = 1`).
   Any page in a daily Audience export that is missing from the config is printed as a NOTE.
3. Run `python src/ingest.py` again.

## Tables

| Table | Grain |
|---|---|
| `dim_account` | one Facebook Page or Instagram account (both Meta ID schemes kept) |
| `fact_post` | one post, lifetime metrics, FB and IG mapped to shared names |
| `fact_page_daily` | one Facebook Page per day (unique user engagements, negative feedback) |
| `ref_pdf_fb_ytd`, `ref_pdf_ig_panel` | team totals transcribed from the Dec 2026 PDF report |
| `export_log` | every file loaded |

## Views

| View | What it adds |
|---|---|
| `v_post` | owned vs collab, original vs reshare, interactions per 1K views, views relative to the account's average, rank within account-year, days since previous post, posts in the last 7 days |
| `v_account_month` | monthly totals per owned account, prior-month comparison, 3-month rolling views |
| `v_team_yoy_matched` | 2025 vs 2026 per team on matched dates (both years cut at the last 2026 post date) |
| `v_page_daily` | daily page engagement with a 28-day rolling sum |

## Definitions

- **Owned**: posted by an account USAngling manages in Business Suite (`is_managed = 1`).
  Collab posts by athletes and sponsors are kept but flagged `collab`.
- **Original**: not a Facebook reshare of someone else's post.
- **Interactions**: Facebook's "Reactions, Comments and Shares"; on Instagram,
  likes + comments + shares + saves.
- **Reach**: Facebook "Viewers" / Instagram "Reach".

## Known data caveats

- Lifetime metrics favor older posts: 2025 posts have had more time to collect views.
- Daily "Unique user engagements" is zero for every page before about June 2025, so it
  cannot support a 2025 vs 2026 comparison.
- Post-level totals will not match the PDF, which used Page-level views.
- No follower counts yet.
