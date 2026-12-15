-- Analysis views. "Owned" = posted by an account USAngling manages in Business Suite.
-- "Original" = not a Facebook reshare of someone else's post.

DROP VIEW IF EXISTS v_post;
CREATE VIEW v_post AS
WITH base AS (
    SELECT p.*, a.account_name, a.team, a.account_type,
           CASE WHEN a.is_managed = 1 THEN 'owned' ELSE 'collab' END AS ownership,
           CASE WHEN COALESCE(p.is_share, 0) = 1 THEN 0 ELSE 1 END AS is_original,
           strftime('%Y', p.publish_date)    AS year,
           strftime('%Y-%m', p.publish_date) AS month,
           julianday(p.publish_date)         AS jday
    FROM fact_post p JOIN dim_account a USING (account_key)
)
SELECT *,
       1000.0 * interactions / NULLIF(views, 0)                              AS interactions_per_1k_views,
       1.0 * interactions / NULLIF(reach, 0)                                 AS interactions_per_reached,
       -- how this post did relative to its own account's typical post that year
       views * 1.0 / AVG(views) OVER (PARTITION BY account_key, year, is_original) AS views_vs_account_avg,
       RANK() OVER (PARTITION BY account_key, year ORDER BY views DESC)      AS views_rank_in_account_year,
       -- posting cadence features
       julianday(publish_time) - julianday(LAG(publish_time) OVER w_acct)    AS days_since_prev_post,
       COUNT(*) OVER (PARTITION BY account_key ORDER BY jday
                      RANGE BETWEEN 6 PRECEDING AND CURRENT ROW)             AS account_posts_last_7d
FROM base
WINDOW w_acct AS (PARTITION BY account_key ORDER BY publish_time);

DROP VIEW IF EXISTS v_account_month;
CREATE VIEW v_account_month AS
WITH m AS (
    SELECT account_key, account_name, team, platform, month,
           COUNT(*) AS posts, SUM(views) AS views, SUM(interactions) AS interactions
    FROM v_post
    WHERE ownership = 'owned' AND is_original = 1
    GROUP BY account_key, account_name, team, platform, month
)
SELECT *,
       1000.0 * interactions / NULLIF(views, 0)                     AS interactions_per_1k_views,
       LAG(views) OVER (PARTITION BY account_key ORDER BY month)    AS prev_active_month_views,
       SUM(views) OVER (PARTITION BY account_key ORDER BY month
                        ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)   AS views_3_active_months
FROM m;

-- Year-over-year on matched dates: both years cut at the same day of year as the
-- latest 2026 post, which fixes the partial-year vs full-year problem in the PDF.
DROP VIEW IF EXISTS v_team_yoy_matched;
CREATE VIEW v_team_yoy_matched AS
WITH cutoff AS (
    SELECT MAX(strftime('%m-%d', publish_date)) AS mmdd FROM fact_post WHERE publish_date >= '2026-01-01'
), y AS (
    SELECT team, platform, year,
           COUNT(*) AS posts, SUM(views) AS views, SUM(interactions) AS interactions
    FROM v_post, cutoff
    WHERE ownership = 'owned' AND is_original = 1 AND team IS NOT NULL
      AND strftime('%m-%d', publish_date) <= cutoff.mmdd
    GROUP BY team, platform, year
)
SELECT y.*, (SELECT mmdd FROM cutoff) AS through_mm_dd,
       1000.0 * interactions / NULLIF(views, 0) AS interactions_per_1k_views,
       ROUND(100.0 * (views - LAG(views) OVER w) / NULLIF(LAG(views) OVER w, 0), 1)             AS views_chg_pct,
       ROUND(100.0 * (posts - LAG(posts) OVER w) / NULLIF(LAG(posts) OVER w, 0), 1)             AS posts_chg_pct,
       ROUND(100.0 * (interactions - LAG(interactions) OVER w) / NULLIF(LAG(interactions) OVER w, 0), 1) AS interactions_chg_pct
FROM y
WINDOW w AS (PARTITION BY team, platform ORDER BY year);

DROP VIEW IF EXISTS v_page_daily;
CREATE VIEW v_page_daily AS
SELECT d.*, a.account_name, a.team,
       SUM(unique_user_engagements) OVER (PARTITION BY account_key ORDER BY date
                                          ROWS BETWEEN 27 PRECEDING AND CURRENT ROW) AS uue_rolling_28d
FROM fact_page_daily d JOIN dim_account a USING (account_key);
