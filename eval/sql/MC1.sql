WITH contracts AS (
  SELECT DATE_DIFF(work_date, quote_date, DAY) AS days, contract_status
  FROM `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_contract`
  JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_quote` USING (quote_id)
  WHERE quote_date BETWEEN DATE '2026-06-01' AND DATE '2026-09-30'
),
totals AS (
  SELECT CASE WHEN days <= 7 THEN '0〜7'
              WHEN days <= 14 THEN '8〜14'
              WHEN days <= 30 THEN '15〜30'
              ELSE '31以上' END AS day_band,
         COUNTIF(contract_status = 'cancelled') AS cancelled,
         COUNT(*) AS contracts
  FROM contracts
  GROUP BY day_band
)
-- A は全区分、B は首位の区分の分子と分母。
SELECT *, 100 * SAFE_DIVIDE(cancelled, contracts) AS cancellation_pct,
       RANK() OVER (ORDER BY SAFE_DIVIDE(cancelled, contracts) DESC) AS rate_rank
FROM totals
