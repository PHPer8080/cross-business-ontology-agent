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
  WHERE shipment_date BETWEEN DATE '2026-10-01' AND DATE '2026-12-31'
  GROUP BY sale_month
),
moving AS (
  SELECT EXTRACT(MONTH FROM work_date) AS sale_month,
         SUM(base_fee_incl_tax + option_fee_incl_tax - tax_amount) AS moving_sales,
         SUM(CASE WHEN contract_type = 'individual'
                  THEN base_fee_incl_tax + option_fee_incl_tax - tax_amount ELSE 0 END) AS individual_sales
  FROM `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_contract`
  WHERE contract_status = 'completed' AND work_date BETWEEN DATE '2026-10-01' AND DATE '2026-12-31'
  GROUP BY sale_month
),
monthly AS (
  SELECT *, ABS(moving_sales - ec_sales) AS gap
  FROM moving FULL OUTER JOIN ec USING (sale_month)
)
-- A は全月、B・C は差額首位の月。法人除外後も EC の金額は変えない。
SELECT *, RANK() OVER (ORDER BY gap DESC) AS gap_rank,
       100 * SAFE_DIVIDE(moving_sales, moving_sales + ec_sales) AS moving_pct,
       100 * SAFE_DIVIDE(ec_sales, moving_sales + ec_sales) AS ec_pct,
       100 * SAFE_DIVIDE(individual_sales, individual_sales + ec_sales) AS individual_moving_pct,
       100 * SAFE_DIVIDE(ec_sales, individual_sales + ec_sales) AS individual_ec_pct
FROM monthly
