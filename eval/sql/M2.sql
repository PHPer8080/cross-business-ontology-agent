WITH quotes AS (
  SELECT EXTRACT(MONTH FROM quote_date) AS quote_month, p.plan_name, c.contract_id,
         c.base_fee_incl_tax + c.option_fee_incl_tax AS amount
  FROM `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_quote` q
  JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_plan` p ON p.plan_sk = q.plan_sk
  LEFT JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_contract` c USING (quote_id)
  WHERE quote_date BETWEEN DATE '2026-10-01' AND DATE '2026-12-31'
),
totals AS (
  SELECT quote_month, plan_name, COUNT(contract_id) AS contracts,
         100 * SAFE_DIVIDE(COUNT(contract_id), COUNT(*)) AS conversion_pct,
         AVG(amount) AS avg_price
  FROM quotes GROUP BY quote_month, plan_name
)
SELECT * FROM totals
