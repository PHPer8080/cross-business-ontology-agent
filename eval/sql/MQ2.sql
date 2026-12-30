WITH quotes AS (
  SELECT EXTRACT(MONTH FROM quote_date) AS quote_month, p.plan_name, c.contract_id,
         c.base_fee_incl_tax + c.option_fee_incl_tax AS amount
  FROM `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_quote` q
  JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_plan` p ON p.plan_sk = q.plan_sk
  LEFT JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_contract` c USING (quote_id)
  WHERE quote_date BETWEEN DATE '2026-10-01' AND DATE '2026-12-31'
),
totals AS (
  SELECT plan_name, COUNT(contract_id) AS contracts,
         100 * SAFE_DIVIDE(COUNT(contract_id), COUNT(*)) AS conversion_pct,
         AVG(amount) AS avg_price
  FROM quotes GROUP BY plan_name
)
SELECT 'A' AS stage, plan_name, NULL AS quote_month, conversion_pct, NULL AS contracts, NULL AS avg_price
FROM totals
UNION ALL
SELECT 'B', plan_name, quote_month, 100 * SAFE_DIVIDE(COUNT(contract_id), COUNT(*)), NULL, NULL
FROM quotes JOIN totals USING (plan_name)
WHERE conversion_pct = (SELECT MIN(conversion_pct) FROM totals)
GROUP BY plan_name, quote_month
UNION ALL
SELECT 'C', plan_name, NULL, NULL, contracts, avg_price FROM totals
