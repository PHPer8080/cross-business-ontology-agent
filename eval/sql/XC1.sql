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
residents AS (
  SELECT member_id, household_member_id, household_id, valid_from, valid_to
  FROM people JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.bridge_household_member` USING (household_member_id)
),
moves AS (
  SELECT contract_id, work_date, household_id, plan_name,
         TIMESTAMP(work_date, 'Asia/Tokyo') AS work_at
  FROM `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_contract` c
  JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_household` h ON h.household_sk = c.work_household_sk
  JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_plan` USING (plan_sk)
  WHERE contract_status = 'completed'
),
eligible AS (
  SELECT DISTINCT m.contract_id, m.work_date, m.plan_name, r.member_id
  FROM moves m JOIN residents r USING (household_id)
  LEFT JOIN residents other ON other.member_id = r.member_id
    AND other.household_member_id != r.household_member_id
    AND other.valid_from <= work_at AND (other.valid_to IS NULL OR work_at < other.valid_to)
  WHERE r.valid_from <= work_at AND (r.valid_to IS NULL OR work_at < r.valid_to)
    AND other.member_id IS NULL
),
-- 期間外や追跡未完了の契約に帰属した注文を古い契約に戻さない。
attributed AS (
  SELECT order_id, work_date, plan_name
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_order`
  JOIN `${EC_PROJECT_ID}.kurashi_works_ec.dim_account` USING (account_sk)
  JOIN terminal USING (customer_id)
  JOIN buyers USING (current_id)
  JOIN eligible USING (member_id)
  WHERE order_status = 'completed' AND DATE_DIFF(order_date, work_date, DAY) BETWEEN 0 AND 89
  QUALIFY ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY work_date DESC, contract_id) = 1
),
refunds AS (
  SELECT shipment_line_id, SUM(refund_excl_tax) AS refund
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_return`
  WHERE return_type = 'refund' AND return_date <= DATE '2026-12-31'
  GROUP BY shipment_line_id
),
sales AS (
  SELECT category, plan_name,
         SUM(shipped_qty * unit_price_excl_tax - allocated_discount_excl_tax - COALESCE(refund, 0)) AS amount
  FROM attributed JOIN `${EC_PROJECT_ID}.kurashi_works_ec.fact_shipment_line` USING (order_id)
  JOIN `${EC_PROJECT_ID}.kurashi_works_ec.dim_product` USING (product_sk)
  LEFT JOIN refunds USING (shipment_line_id)
  WHERE work_date BETWEEN DATE '2026-06-01' AND DATE '2026-09-30'
    AND shipment_date <= DATE '2026-12-31' AND item_type = 'product'
  GROUP BY category, plan_name
),
categories AS (
  SELECT category, SUM(amount) AS total,
         SUM(CASE WHEN plan_name = '単身' THEN amount ELSE 0 END) AS single_sales,
         SUM(CASE WHEN plan_name = '家族' THEN amount ELSE 0 END) AS family_sales
  FROM sales GROUP BY category
)
SELECT category, 100 * SAFE_DIVIDE(total, SUM(total) OVER ()) AS share_pct,
       RANK() OVER (ORDER BY total DESC) AS category_rank,
       100 * SAFE_DIVIDE(single_sales, SUM(single_sales) OVER ()) AS single_pct,
       100 * SAFE_DIVIDE(family_sales, SUM(family_sales) OVER ()) AS family_pct
FROM categories
