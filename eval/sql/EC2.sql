WITH refunds AS (
  SELECT shipment_line_id, SUM(refund_excl_tax) AS refund
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_return`
  WHERE return_type = 'refund' AND return_date <= DATE '2026-12-31'
  GROUP BY shipment_line_id
),
orders AS (
  SELECT order_id, EXTRACT(MONTH FROM o.order_date) AS order_month,
         o.account_sk IS NULL AS guest, SUM(shipped_qty * unit_price_excl_tax - allocated_discount_excl_tax - COALESCE(refund, 0)) AS amount
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_order` o JOIN `${EC_PROJECT_ID}.kurashi_works_ec.fact_shipment_line` USING (order_id)
  LEFT JOIN refunds USING (shipment_line_id)
  WHERE o.order_status = 'completed' AND o.order_date BETWEEN DATE '2026-06-01' AND DATE '2026-09-30'
    AND shipment_date <= DATE '2026-12-31'
  GROUP BY order_id, order_month, guest
)
SELECT order_month, 100 * SAFE_DIVIDE(COUNTIF(guest), COUNT(*)) AS guest_pct,
       AVG(CASE WHEN guest THEN amount END) AS guest_price,
       AVG(CASE WHEN NOT guest THEN amount END) AS member_price
FROM orders GROUP BY order_month
