WITH refunds AS (
  SELECT shipment_line_id, SUM(returned_qty) AS returned, SUM(refund_excl_tax) AS refund
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_return`
  WHERE return_type = 'refund' AND return_date <= DATE '2026-12-31'
  GROUP BY shipment_line_id
),
products AS (
  SELECT product_id, SUM(shipped_qty) AS shipped,
         SUM(COALESCE(returned, 0)) AS returned, SUM(COALESCE(refund, 0)) AS refund
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_shipment_line`
  JOIN `${EC_PROJECT_ID}.kurashi_works_ec.dim_product` USING (product_sk)
  LEFT JOIN refunds USING (shipment_line_id)
  WHERE item_type = 'product' AND shipment_date BETWEEN DATE '2026-08-01' AND DATE '2026-12-31'
  GROUP BY product_id
)
-- A は全商品。B・C は同率境界で実際に選んだ3商品に限定して返金額を比較する。
SELECT *, 100 * SAFE_DIVIDE(returned, shipped) AS return_pct,
       RANK() OVER (ORDER BY SAFE_DIVIDE(returned, shipped) DESC) AS return_rank
FROM products
