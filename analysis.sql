-- Coffee Corners: questions about the coming days, answered in SQL.
-- Runs against data/coffee.db. Run them all with: python analysis.py
-- Each query starts with a "-- ## title" line, which analysis.py uses to split the file.


-- ## 1. Day by day: how good are the coming days?
-- One row per day. In SQLite a comparison such as (best_score = 10) is 1 when true and 0 when
-- false, so SUM() of it counts the spots that reach 10.
SELECT day,
       COUNT(*)                     AS spots,
       SUM(best_score = 10)         AS reach_10,
       ROUND(AVG(best_score), 2)    AS avg_best_score,
       MIN(best_score)              AS worst_best_score
FROM daily_ranking
GROUP BY day
ORDER BY day;


-- ## 2. Which region is best each day?
-- Step 1 (the CTE): average every region's spots, per day.
-- Step 2: RANK() the regions within each day. Unlike ROW_NUMBER(), RANK() gives equal rows the
-- same rank (1, 1, 3), so two regions that are exactly as good share first place.
WITH per_region AS (
    SELECT day, region,
           COUNT(*)                                     AS spots,
           ROUND(AVG(best_score), 2)                    AS avg_best_score,
           ROUND(AVG(comfort), 3)                       AS avg_comfort,
           ROUND(100.0 * SUM(best_score = 10) / COUNT(*), 1) AS pct_reach_10
    FROM daily_ranking
    GROUP BY day, region
)
SELECT day, region, spots, avg_best_score, avg_comfort, pct_reach_10,
       RANK() OVER (PARTITION BY day ORDER BY avg_best_score DESC, avg_comfort DESC) AS region_rank
FROM per_region
ORDER BY day, region_rank;


-- ## 3. When is coffee time? The next full day, hour by hour
-- next_day is the first day whose 07:00 is still ahead, so all its coffee hours are there.
-- best_hours counts the spots whose best hour of the day is this one (from the ranking view).
WITH next_day AS (
    SELECT MIN(date(time)) AS day
    FROM hourly_scores
    WHERE strftime('%H', time) = '07'
),
best_hours AS (
    SELECT best_hour, COUNT(*) AS spots_at_their_best
    FROM daily_ranking
    WHERE day = (SELECT day FROM next_day)
    GROUP BY best_hour
)
SELECT strftime('%H:00', h.time)               AS hour,
       ROUND(AVG(h.score), 2)                  AS avg_score,
       ROUND(100.0 * AVG(h.score = 10), 1)     AS pct_reach_10,
       COALESCE(b.spots_at_their_best, 0)      AS spots_at_their_best
FROM hourly_scores AS h
LEFT JOIN best_hours AS b ON b.best_hour = h.time
WHERE date(h.time) = (SELECT day FROM next_day)
GROUP BY h.time
ORDER BY h.time;


-- ## 4. Springs, viewpoints or picnic sites: which kind does best?
-- Over all coming days. The score does not look at the kind (and shade is unknown), so any
-- difference here comes from where each kind tends to be in the country.
SELECT kind,
       COUNT(DISTINCT osm_id)                       AS spots,
       ROUND(AVG(best_score), 2)                    AS avg_best_score,
       ROUND(AVG(comfort), 3)                       AS avg_comfort,
       ROUND(100.0 * SUM(best_score = 10) / COUNT(*), 1) AS pct_reach_10
FROM daily_ranking
GROUP BY kind
ORDER BY avg_best_score DESC, avg_comfort DESC;


-- ## 5. Top 5 per region for the weekend (Friday and Saturday)
-- strftime('%w', day) is the day of the week as text: '0' is Sunday ... '5' Friday, '6' Saturday.
-- Empty when the forecast does not reach the weekend yet.
SELECT day,
       CASE strftime('%w', day) WHEN '5' THEN 'שישי' ELSE 'שבת' END AS weekday,
       region, rank_in_region, name, kind,
       strftime('%H:00', best_hour) AS best_hour, best_score, comfort
FROM daily_ranking
WHERE strftime('%w', day) IN ('5', '6')
  AND rank_in_region <= 5
ORDER BY day, region, rank_in_region;


-- ## 6. Biggest change from one day to the next
-- LAG() reads a value from the previous row of the same window: here, the same spot's best score
-- on the day before. The first day of every spot has no previous row, so LAG() gives NULL there.
WITH with_previous AS (
    SELECT osm_id, name, region, day, best_score,
           LAG(day)        OVER (PARTITION BY osm_id ORDER BY day) AS previous_day,
           LAG(best_score) OVER (PARTITION BY osm_id ORDER BY day) AS previous_score
    FROM daily_ranking
)
SELECT name, region, previous_day, previous_score, day, best_score,
       ROUND(best_score - previous_score, 1) AS change
FROM with_previous
WHERE previous_score IS NOT NULL
ORDER BY ABS(best_score - previous_score) DESC, name
LIMIT 10;
