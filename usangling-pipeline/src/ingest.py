"""Load Meta Business Suite exports into one SQLite database.

Usage:
    python src/ingest.py                      # reads data/raw, data/reference, config/accounts.csv
    python src/ingest.py --db data/usangling.db --raw data/raw

The database is rebuilt from scratch on every run, so the result depends only on
the files present. File type is detected from the header row, not the filename.
Identical files (same content hash) are loaded once. A post that appears in more
than one export keeps the row from the export that ends latest, because its
lifetime metrics are the most mature.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

FB_POST_TYPES = {"Photos": "photo", "Videos": "video", "Reels": "reel", "Links": "link", "Text": "text"}
IG_POST_TYPES = {"IG image": "photo", "IG reel": "reel", "IG carousel": "carousel"}
MONTHS = {m: i for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


# ---------------------------------------------------------------- helpers
def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def detect_kind(cols: list[str]) -> str | None:
    s = set(cols)
    if {"Post ID", "Account username"} <= s:
        return "ig_post"
    if {"Post ID", "Page name"} <= s:
        return "fb_post"
    if {"Page name", "Unique user engagements"} <= s:
        return "fb_page_daily"
    if "fb_rank" in s:
        return "ref_pdf_fb_ytd"
    if "ig_panel_views_total" in s:
        return "ref_pdf_ig_panel"
    return None


def export_end(name: str) -> str:
    """Read the window end from names like 'Jan-01-2026_Dec-14-2026_...csv'."""
    m = re.search(r"[A-Z][a-z]{2}-\d{2}-\d{4}_([A-Z][a-z]{2})-(\d{2})-(\d{4})", name)
    if not m:
        return "1900-01-01"
    mon, day, year = m.groups()
    return f"{year}-{MONTHS[mon]:02d}-{day}"


def account_key(platform: str, name: str) -> str:
    return f"{platform}:{name.strip().lower()}"


def to_int(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce").astype("Int64")


def col(df: pd.DataFrame, name: str) -> pd.Series:
    """Column by name, or all-NA if this export doesn't have it."""
    return df[name] if name in df.columns else pd.Series(pd.NA, index=df.index)


# ---------------------------------------------------------------- parsers
def parse_fb_post(df: pd.DataFrame) -> pd.DataFrame:
    t = pd.to_datetime(df["Publish time"], format="%m/%d/%Y %H:%M")
    out = pd.DataFrame({
        "platform": "facebook",
        "post_id": df["Post ID"].astype(str),
        "account_name": df["Page name"].str.strip(),
        "post_export_id": df["Page ID"].astype(str),
        "publish_time": t.dt.strftime("%Y-%m-%d %H:%M"),
        "publish_date": t.dt.strftime("%Y-%m-%d"),
        "post_type": df["Post type"].map(FB_POST_TYPES).fillna(df["Post type"].str.lower()),
        "is_share": to_int(df["Is share"]),
        "is_crosspost": to_int(df["Is crosspost"]),
        "caption": df["Title"].fillna(df["Description"]),
        "permalink": df["Permalink"],
        "duration_sec": pd.to_numeric(df["Duration (sec)"], errors="coerce"),
        "views": to_int(df["Views"]),
        "reach": to_int(df["Viewers"]),
        "reactions": to_int(df["Reactions"]),
        "comments": to_int(df["Comments"]),
        "shares": to_int(df["Shares"]),
        "saves": pd.Series(pd.NA, index=df.index, dtype="Int64"),
        "follows": pd.Series(pd.NA, index=df.index, dtype="Int64"),
        "total_clicks": to_int(df["Total clicks"]),
        "link_clicks": to_int(df["Link Clicks"]),
        "seconds_viewed": pd.to_numeric(col(df, "Seconds viewed"), errors="coerce"),
        "interactions": to_int(df["Reactions, Comments and Shares"]),
    })
    return out


def parse_ig_post(df: pd.DataFrame) -> pd.DataFrame:
    t = pd.to_datetime(df["Publish time"], format="%m/%d/%Y %H:%M")
    likes, comments, shares, saves = (to_int(df[c]) for c in ["Likes", "Comments", "Shares", "Saves"])
    out = pd.DataFrame({
        "platform": "instagram",
        "post_id": df["Post ID"].astype(str),
        "account_name": df["Account name"].str.strip(),
        "username": df["Account username"],
        "post_export_id": df["Account ID"].astype(str),
        "publish_time": t.dt.strftime("%Y-%m-%d %H:%M"),
        "publish_date": t.dt.strftime("%Y-%m-%d"),
        "post_type": df["Post type"].map(IG_POST_TYPES).fillna(df["Post type"].str.lower()),
        "is_share": pd.Series(pd.NA, index=df.index, dtype="Int64"),
        "is_crosspost": pd.Series(pd.NA, index=df.index, dtype="Int64"),
        "caption": df["Description"],
        "permalink": df["Permalink"],
        "duration_sec": pd.to_numeric(df["Duration (sec)"], errors="coerce"),
        "views": to_int(df["Views"]),
        "reach": to_int(df["Reach"]),
        "reactions": likes,
        "comments": comments,
        "shares": shares,
        "saves": saves,
        "follows": to_int(df["Follows"]),
        "total_clicks": pd.Series(pd.NA, index=df.index, dtype="Int64"),
        "link_clicks": pd.Series(pd.NA, index=df.index, dtype="Int64"),
        "seconds_viewed": pd.Series(pd.NA, index=df.index, dtype="Float64"),
        "interactions": likes.fillna(0) + comments.fillna(0) + shares.fillna(0) + saves.fillna(0),
    })
    return out


def parse_fb_daily(df: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "account_name": df["Page name"].str.strip(),
        "insights_id": df["Page ID"].astype(str),
        "date": pd.to_datetime(df["Date"], format="%m/%d/%Y").dt.strftime("%Y-%m-%d"),
        "unique_user_engagements": to_int(df["Unique user engagements"]),
        "negative_feedback": to_int(df["Overall negative feedback"]),
        "neg_hide_all": to_int(df["Overall negative feedback: Hide all"]),
        "neg_hide": to_int(df["Overall negative feedback: Hide"]),
        "neg_report_spam": to_int(df["Overall negative feedback: Report as spam"]),
        "neg_unlike_page": to_int(df["Overall negative feedback: Unlike Page"]),
        "neg_click_x": to_int(df["Overall negative feedback: Click X button"]),
        "unique_negative_feedback": to_int(df["Unique negative feedback from users"]),
    })


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(ROOT / "data" / "usangling.db"))
    ap.add_argument("--raw", default=str(ROOT / "data" / "raw"))
    ap.add_argument("--reference", default=str(ROOT / "data" / "reference"))
    ap.add_argument("--accounts", default=str(ROOT / "config" / "accounts.csv"))
    args = ap.parse_args()

    files = sorted(Path(args.raw).glob("*.csv")) + sorted(Path(args.reference).glob("*.csv"))
    seen, posts, daily, refs, log = set(), [], [], {}, []
    for f in files:
        h = sha256(f)
        if h in seen:
            print(f"skip duplicate file: {f.name}")
            continue
        seen.add(h)
        df = pd.read_csv(f, encoding="utf-8-sig", dtype=str)
        kind = detect_kind(list(df.columns))
        if kind is None:
            print(f"WARNING unrecognized export, not loaded: {f.name}")
            continue
        if kind == "fb_post":
            p = parse_fb_post(df)
        elif kind == "ig_post":
            p = parse_ig_post(df)
        if kind in ("fb_post", "ig_post"):
            p["source_file"], p["export_end"] = f.name, export_end(f.name)
            posts.append(p)
        elif kind == "fb_page_daily":
            d = parse_fb_daily(df)
            d["source_file"] = f.name
            daily.append(d)
        else:
            refs[kind] = df
        log.append((h, f.name, kind, len(df), datetime.now(timezone.utc).isoformat(timespec="seconds")))

    posts_df = pd.concat(posts, ignore_index=True) if posts else pd.DataFrame()
    daily_df = pd.concat(daily, ignore_index=True) if daily else pd.DataFrame()

    # Same post in several exports (overlapping windows or collab duplicates): keep latest export.
    n_before = len(posts_df)
    posts_df = (posts_df.sort_values("export_end")
                .drop_duplicates(["platform", "post_id"], keep="last"))
    print(f"posts: {n_before} rows read, {len(posts_df)} unique")
    daily_df = daily_df.sort_values("source_file").drop_duplicates(["account_name", "date"], keep="last")

    # ---- accounts: seed from config, then add anything else seen in the data
    seed = pd.read_csv(args.accounts, dtype=str).fillna("")
    accounts = {}
    for r in seed.itertuples():
        k = account_key(r.platform, r.account_name)
        accounts[k] = dict(account_key=k, platform=r.platform, account_name=r.account_name,
                           username=r.username or None, post_export_id=None, insights_id=None,
                           team=r.team or None, is_managed=int(r.is_managed or 0),
                           account_type=r.account_type or "collaborator", notes=r.notes or None)
    ig_user_to_key = {a["username"].lower(): k for k, a in accounts.items()
                      if a["platform"] == "instagram" and a["username"]}

    def resolve(platform, name, username=None):
        username = None if pd.isna(username) else username
        if pd.isna(name):
            name = username or "(unknown)"
        if platform == "instagram" and username and username.lower() in ig_user_to_key:
            return ig_user_to_key[username.lower()]
        k = account_key(platform, name)
        if k not in accounts:
            accounts[k] = dict(account_key=k, platform=platform, account_name=name, username=username,
                               post_export_id=None, insights_id=None, team=None, is_managed=0,
                               account_type="collaborator", notes="auto-added from export")
        return k

    posts_df["account_key"] = [resolve(r.platform, r.account_name, getattr(r, "username", None))
                               for r in posts_df.itertuples()]
    for r in posts_df.drop_duplicates("account_key").itertuples():
        accounts[r.account_key]["post_export_id"] = r.post_export_id
    if not daily_df.empty:
        daily_df["account_key"] = [resolve("facebook", n) for n in daily_df["account_name"]]
        for r in daily_df.drop_duplicates("account_key").itertuples():
            accounts[r.account_key]["insights_id"] = r.insights_id
            if accounts[r.account_key]["is_managed"] == 0 and accounts[r.account_key]["notes"] == "auto-added from export":
                print(f"NOTE managed page not in config/accounts.csv: {r.account_name}")

    # ---- write
    db = Path(args.db)
    db.parent.mkdir(parents=True, exist_ok=True)
    if db.exists():
        db.unlink()
    con = sqlite3.connect(db)
    con.executescript((ROOT / "sql" / "schema.sql").read_text())
    pd.DataFrame(accounts.values()).to_sql("dim_account", con, if_exists="append", index=False)
    post_cols = [c for c in pd.read_sql("SELECT * FROM fact_post LIMIT 0", con).columns]
    posts_df[post_cols].to_sql("fact_post", con, if_exists="append", index=False)
    day_cols = [c for c in pd.read_sql("SELECT * FROM fact_page_daily LIMIT 0", con).columns]
    if not daily_df.empty:
        daily_df[day_cols].to_sql("fact_page_daily", con, if_exists="append", index=False)
    for name, df in refs.items():
        df.to_sql(name, con, if_exists="replace", index=False)
    con.executemany("INSERT INTO export_log VALUES (?,?,?,?,?)", log)
    con.executescript((ROOT / "sql" / "views.sql").read_text())
    con.commit()

    # ---- summary
    print(pd.read_sql("""SELECT a.platform, COALESCE(a.team,'(collaborator)') AS team,
                                COUNT(*) AS posts, SUM(p.views) AS views
                         FROM fact_post p JOIN dim_account a USING (account_key)
                         WHERE a.is_managed = 1 OR a.team IS NOT NULL
                         GROUP BY 1,2 ORDER BY 1, views DESC""", con).to_string(index=False))
    con.close()
    print(f"\nwrote {db}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
