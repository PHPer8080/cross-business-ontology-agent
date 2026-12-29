WITH refunds AS (
  SELECT shipment_line_id, SUM(refund_excl_tax) AS refund
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_return`
  WHERE return_type = 'refund' AND return_date <= DATE '2026-12-31'
  GROUP BY shipment_line_id
),
products AS (
  SELECT EXTRACT(MONTH FROM shipment_date) AS sale_month, category, product_id,
         SUM(shipped_qty * unit_price_excl_tax - allocated_discount_excl_tax - COALESCE(refund, 0)) AS sales
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_shipment_line`
  JOIN `${EC_PROJECT_ID}.kurashi_works_ec.dim_product` USING (product_sk)
  LEFT JOIN refunds USING (shipment_line_id)
  WHERE item_type = 'product' AND shipment_date BETWEEN DATE '2026-10-01' AND DATE '2026-12-31'
  GROUP BY sale_month, category, product_id
),
monthly AS (
  SELECT sale_month, SUM(sales) AS sales FROM products GROUP BY sale_month
),
changes AS (
  SELECT m.sale_month, m.sales - p.sales AS delta
  FROM monthly m JOIN monthly p ON p.sale_month = m.sale_month - 1
),
-- 片月にしかない商品も差額に含める。月そのものの欠測は補完しない。
pairs AS (
  SELECT c.sale_month, category, product_id,
         SUM(CASE WHEN p.sale_month = c.sale_month THEN sales ELSE -sales END) AS delta
  FROM changes c JOIN products p ON p.sale_month BETWEEN c.sale_month - 1 AND c.sale_month
  WHERE c.delta = (SELECT MIN(delta) FROM changes)
  GROUP BY c.sale_month, category, product_id
)
SELECT 'A' AS stage, sale_month, NULL AS category, NULL AS product_id, sales AS amount FROM monthly
UNION ALL
SELECT 'B', sale_month, category, NULL, SUM(delta) FROM pairs GROUP BY sale_month, category
UNION ALL
SELECT 'C', sale_month, category, product_id, delta FROM pairs
QUALIFY RANK() OVER (PARTITION BY sale_month ORDER BY delta) = 1
