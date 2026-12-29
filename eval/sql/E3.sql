WITH RECURSIVE merges AS (
  SELECT merged_from_id, merged_to_id
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.bridge_account_merge`
  WHERE merged_at < TIMESTAMP '2027-01-01 00:00:00+09'
),
paths AS (
  SELECT customer_id, customer_id AS current_id
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.dim_account`
  UNION ALL
  SELECT p.customer_id, m.merged_to_id
  FROM paths p JOIN merges m ON p.current_id = m.merged_from_id
),
terminal AS (
  SELECT DISTINCT customer_id, current_id
  FROM paths LEFT JOIN merges ON current_id = merged_from_id
  WHERE merged_from_id IS NULL
),
registered AS (
  SELECT current_id FROM terminal JOIN `${EC_PROJECT_ID}.kurashi_works_ec.dim_account` USING (customer_id)
  GROUP BY current_id HAVING MIN(registered_at) >= TIMESTAMP '2025-06-01 00:00:00+09'
),
orders AS (
  SELECT current_id, order_date,
         ROW_NUMBER() OVER (PARTITION BY current_id ORDER BY ordered_at, order_id) AS seq,
         LEAD(order_date) OVER (PARTITION BY current_id ORDER BY ordered_at, order_id) AS second_date
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_order`
  JOIN `${EC_PROJECT_ID}.kurashi_works_ec.dim_account` USING (account_sk)
  JOIN terminal USING (customer_id)
  JOIN registered USING (current_id)
  WHERE order_status = 'completed' AND order_date <= DATE '2026-12-31'
),
cohorts AS (
  SELECT EXTRACT(MONTH FROM order_date) AS first_month, COUNT(*) AS customers,
         COUNTIF(DATE_DIFF(second_date, order_date, DAY) BETWEEN 0 AND 89) AS repeaters
  FROM orders WHERE seq = 1 AND order_date BETWEEN DATE '2026-06-01' AND DATE '2026-09-30'
  GROUP BY first_month
)
SELECT first_month, 100 * SAFE_DIVIDE(repeaters, customers) AS repeat_pct FROM cohorts
