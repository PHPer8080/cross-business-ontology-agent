-- 大型家電（冷蔵庫・洗濯機）購入会員の 90 日以内引越し成約率（全体 + 初回対象購入月別）。
-- Stage A の定義は single_cross_2.sql と同一。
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
first_purchase AS (
  SELECT current_id, MIN(ordered_at) AS first_at
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_order` o
  JOIN `${EC_PROJECT_ID}.kurashi_works_ec.dim_account` USING (account_sk)
  JOIN terminal USING (customer_id)
  WHERE order_status = 'completed' AND o.order_date BETWEEN DATE '2026-06-01' AND DATE '2026-09-30'
    AND EXISTS (
      SELECT 1 FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_order_line` l
      JOIN `${EC_PROJECT_ID}.kurashi_works_ec.dim_product` USING (product_sk)
      WHERE l.order_id = o.order_id AND category IN ('冷蔵庫', '洗濯機')
    )
  GROUP BY current_id
),
converted AS (
  SELECT DISTINCT current_id
  FROM first_purchase JOIN buyers USING (current_id)
  JOIN residents r USING (member_id)
  JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_household` h USING (household_id)
  JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_contract` c ON c.contract_household_sk = h.household_sk
  LEFT JOIN residents other ON other.member_id = r.member_id
    AND other.household_member_id != r.household_member_id
    AND other.valid_from <= contracted_at AND (other.valid_to IS NULL OR contracted_at < other.valid_to)
  WHERE first_at < contracted_at AND DATE_DIFF(contract_date, DATE(first_at, 'Asia/Tokyo'), DAY) BETWEEN 0 AND 89
    AND r.valid_from <= contracted_at AND (r.valid_to IS NULL OR contracted_at < r.valid_to)
    AND other.member_id IS NULL
)
SELECT 'A' AS stage, NULL AS purchase_month,
       COUNT(*) AS customers,
       COUNT(c.current_id) AS converted_customers,
       100 * SAFE_DIVIDE(COUNT(c.current_id), COUNT(*)) AS conversion_pct
FROM first_purchase LEFT JOIN converted c USING (current_id)
UNION ALL
SELECT 'B', EXTRACT(MONTH FROM first_at AT TIME ZONE 'Asia/Tokyo'),
       COUNT(*),
       COUNT(c.current_id),
       100 * SAFE_DIVIDE(COUNT(c.current_id), COUNT(*))
FROM first_purchase LEFT JOIN converted c USING (current_id)
GROUP BY 2
