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
-- 退会後も過去の関係は残し、基準日までに訂正された誤紐付けだけを除く。
links AS (
  SELECT business, local_id, member_id
  FROM `member_platform.member_links`
  WHERE linked_at < TIMESTAMP '2027-01-01 00:00:00+09'
    AND (unlinked_at IS NULL OR unlinked_at >= TIMESTAMP '2027-01-01 00:00:00+09'
         OR unlink_reason = 'withdrawn')
),
buyers AS (
  SELECT current_id, MIN(member_id) AS member_id
  FROM terminal JOIN links ON customer_id = local_id
  WHERE business = 'appliance'
  GROUP BY current_id HAVING COUNT(DISTINCT links.member_id) = 1
),
people AS (
  SELECT local_id AS household_member_id, MIN(member_id) AS member_id
  FROM links WHERE business = 'moving'
  GROUP BY local_id HAVING COUNT(DISTINCT links.member_id) = 1
),
refunds AS (
  SELECT shipment_line_id, SUM(refund_excl_tax) AS refund
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_return`
  WHERE return_type = 'refund' AND return_date <= DATE '2026-12-31'
  GROUP BY shipment_line_id
),
transactions AS (
  SELECT member_id, contract_id, CAST(NULL AS STRING) AS order_id,
         base_fee_incl_tax + option_fee_incl_tax - tax_amount AS amount
  FROM `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_contract` c
  JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_member` u ON c.user_member_sk = u.member_sk
  LEFT JOIN people USING (household_member_id)
  WHERE contract_status = 'completed' AND work_date BETWEEN DATE '2026-10-01' AND DATE '2026-12-31'
  UNION ALL
  SELECT member_id, NULL, order_id, SUM(shipped_qty * unit_price_excl_tax - allocated_discount_excl_tax - COALESCE(refund, 0))
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_shipment_line`
  LEFT JOIN refunds USING (shipment_line_id)
  LEFT JOIN `${EC_PROJECT_ID}.kurashi_works_ec.dim_account` USING (account_sk)
  LEFT JOIN terminal USING (customer_id)
  LEFT JOIN buyers USING (current_id)
  WHERE shipment_date BETWEEN DATE '2026-10-01' AND DATE '2026-12-31'
  GROUP BY member_id, order_id
),
observations AS (
  SELECT member_id, COUNT(DISTINCT contract_id) AS contracts, COUNT(DISTINCT order_id) AS orders,
         SUM(amount) AS sales
  FROM transactions GROUP BY member_id
)
SELECT CASE WHEN member_id IS NULL THEN '帰属不能'
            WHEN contracts = 0 THEN '家電ECのみ観測'
            WHEN orders = 0 THEN '引越しのみ観測'
            ELSE '両事業で観測' END AS segment,
       SUM(sales) AS sales, SUM(contracts) AS contracts, SUM(orders) AS orders
FROM observations GROUP BY segment
