WITH refunds AS (
  SELECT shipment_line_id, SUM(refund_excl_tax) AS refund
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_return`
  WHERE return_type = 'refund' AND return_date <= DATE '2026-12-31'
  GROUP BY shipment_line_id
),
monthly AS (
  SELECT EXTRACT(MONTH FROM shipment_date) AS sale_month, category, SUM(shipped_qty * unit_price_excl_tax - allocated_discount_excl_tax - COALESCE(refund, 0)) AS sales
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_shipment_line`
  JOIN `${EC_PROJECT_ID}.kurashi_works_ec.dim_product` USING (product_sk)
  LEFT JOIN refunds USING (shipment_line_id)
  WHERE item_type = 'product' AND shipment_date BETWEEN DATE '2026-09-01' AND DATE '2026-12-31'
  GROUP BY sale_month, category
)
SELECT m.sale_month, m.category, m.sales, 100 * SAFE_DIVIDE(m.sales, p.sales) AS prior_pct
FROM monthly m LEFT JOIN monthly p ON p.sale_month = m.sale_month - 1 AND p.category = m.category
WHERE m.sale_month >= 10
