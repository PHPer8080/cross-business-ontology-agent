-- 配布前後比較（Stage A）と購入者区分（Stage B）を組み合わせた事業横断深掘り用 SQL。
-- Stage A の定義は single_cross_1.sql、Stage B の定義は single_cross_3.sql と同一。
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
  SELECT contract_id, work_date, household_id, user_member_sk,
         TIMESTAMP(work_date, 'Asia/Tokyo') AS work_at
  FROM `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_contract` c
  JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_household` h ON h.household_sk = c.work_household_sk
  WHERE contract_status = 'completed'
),
eligible AS (
  SELECT DISTINCT m.contract_id, m.work_date, r.member_id, m.user_member_sk, r.household_member_id
  FROM moves m JOIN residents r USING (household_id)
  LEFT JOIN residents other ON other.member_id = r.member_id
    AND other.household_member_id != r.household_member_id
    AND other.valid_from <= work_at AND (other.valid_to IS NULL OR work_at < other.valid_to)
  WHERE r.valid_from <= work_at AND (r.valid_to IS NULL OR work_at < r.valid_to)
    AND other.member_id IS NULL
),
attributed AS (
  SELECT order_id, contract_id, user_member_sk, household_member_id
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
amounts AS (
  SELECT order_id, SUM(shipped_qty * unit_price_excl_tax - allocated_discount_excl_tax - COALESCE(refund, 0)) AS amount
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_shipment_line` LEFT JOIN refunds USING (shipment_line_id)
  WHERE shipment_date <= DATE '2026-12-31'
  GROUP BY order_id
),
cohort AS (
  SELECT household_id, order_id, amount,
         CASE WHEN work_date < DATE '2026-08-01' THEN '配布前' ELSE '配布後' END AS period_group
  FROM moves LEFT JOIN attributed USING (contract_id)
  LEFT JOIN amounts USING (order_id)
  WHERE work_date BETWEEN DATE '2026-06-01' AND DATE '2026-09-30'
),
totals AS (
  SELECT period_group,
         COUNT(DISTINCT household_id) AS households,
         COUNT(DISTINCT CASE WHEN order_id IS NOT NULL THEN household_id END) AS purchasing,
         COALESCE(SUM(amount), 0) AS sales
  FROM cohort GROUP BY period_group
),
buyer_households AS (
  SELECT household_id,
         MAX(CASE WHEN a.household_member_id = u.household_member_id THEN 1 ELSE 0 END) AS buyer_self,
         MAX(CASE WHEN a.household_member_id != u.household_member_id THEN 1 ELSE 0 END) AS buyer_other
  FROM attributed a JOIN moves USING (contract_id)
  JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_member` u ON u.member_sk = a.user_member_sk
  WHERE work_date BETWEEN DATE '2026-06-01' AND DATE '2026-09-30'
  GROUP BY household_id
)
SELECT 'A' AS stage, period_group, NULL AS buyer_type,
       households, purchasing, 100 * SAFE_DIVIDE(purchasing, households) AS purchase_pct, sales
FROM totals
UNION ALL
SELECT 'B', NULL,
       CASE WHEN buyer_self = 0 THEN '本人以外のみ' WHEN buyer_other = 0 THEN '本人のみ' ELSE '両方' END,
       COUNT(*), NULL, NULL, NULL
FROM buyer_households
GROUP BY 3
