WITH refunds AS (
  SELECT shipment_line_id, SUM(refund_excl_tax) AS refund
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_return`
  WHERE return_type = 'refund' AND return_date <= DATE '2026-12-31'
  GROUP BY shipment_line_id
),
ec AS (
  SELECT EXTRACT(MONTH FROM shipment_date) AS sale_month,
         SUM(shipped_qty * unit_price_excl_tax - allocated_discount_excl_tax - COALESCE(refund, 0)) AS ec_sales
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_shipment_line`
  LEFT JOIN refunds USING (shipment_line_id)
  WHERE shipment_date BETWEEN DATE '2026-09-01' AND DATE '2026-12-31'
  GROUP BY sale_month
),
moving AS (
  SELECT EXTRACT(MONTH FROM work_date) AS sale_month,
         SUM(base_fee_incl_tax + option_fee_incl_tax - tax_amount) AS moving_sales
  FROM `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_contract`
  WHERE contract_status = 'completed' AND work_date BETWEEN DATE '2026-09-01' AND DATE '2026-12-31'
  GROUP BY sale_month
),
monthly AS (
  SELECT sale_month, '引越し' AS business, moving_sales AS sales FROM moving
  UNION ALL
  SELECT sale_month, '家電EC', ec_sales FROM ec
)
SELECT m.sale_month, m.business, m.sales, 100 * SAFE_DIVIDE(m.sales, p.sales) AS prior_pct
FROM monthly m LEFT JOIN monthly p ON m.business = p.business AND p.sale_month = m.sale_month - 1
WHERE m.sale_month >= 10
