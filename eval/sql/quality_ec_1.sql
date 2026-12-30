WITH refunds AS (
  SELECT shipment_line_id,
         SUM(refund_excl_tax) AS refund,
         SUM(returned_qty) AS ret_qty
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_return`
  WHERE return_type = 'refund' AND return_date <= DATE '2026-12-31'
  GROUP BY shipment_line_id
),
lines AS (
  SELECT EXTRACT(MONTH FROM shipment_date) AS sale_month,
         category,
         shipped_qty,
         COALESCE(ret_qty, 0) AS ret_qty,
         COALESCE(refund, 0) AS refund,
         shipped_qty * unit_price_excl_tax - allocated_discount_excl_tax - COALESCE(refund, 0) AS net_sales
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_shipment_line`
  JOIN `${EC_PROJECT_ID}.kurashi_works_ec.dim_product` USING (product_sk)
  LEFT JOIN refunds USING (shipment_line_id)
  WHERE item_type = 'product' AND shipment_date BETWEEN DATE '2026-10-01' AND DATE '2026-12-31'
),
cat_totals AS (
  SELECT category, SUM(net_sales) AS sales FROM lines GROUP BY category
)
SELECT 'A' AS stage, category, NULL AS sale_month, sales, NULL AS return_pct, NULL AS refund
FROM cat_totals
UNION ALL
SELECT 'B', l.category, l.sale_month, SUM(l.net_sales), NULL, NULL
FROM lines l JOIN cat_totals c USING (category)
WHERE c.sales = (SELECT MAX(sales) FROM cat_totals)
GROUP BY l.category, l.sale_month
UNION ALL
SELECT 'C', NULL, NULL, NULL, 100 * SAFE_DIVIDE(SUM(ret_qty), SUM(shipped_qty)), SUM(refund)
FROM lines
