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
last_quote AS (
  SELECT household_id, MAX(quote_date) AS start_date
  FROM `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_quote` JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_household` USING (household_sk)
  WHERE quote_date BETWEEN DATE '2026-06-01' AND DATE '2026-09-30' GROUP BY household_id
),
cohort AS (
  SELECT household_id, start_date, TIMESTAMP(start_date, 'Asia/Tokyo') AS start_at
  FROM last_quote q
  WHERE DATE_DIFF(DATE '2026-12-31', start_date, DAY) >= 89
    AND NOT EXISTS (
      SELECT 1 FROM `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_contract` c
      JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_household` h ON c.contract_household_sk = h.household_sk
      WHERE h.household_id = q.household_id AND DATE_DIFF(contract_date, start_date, DAY) BETWEEN 0 AND 89
    )
),
purchases AS (
  SELECT DISTINCT member_id, order_date
  FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_order` o
  JOIN `${EC_PROJECT_ID}.kurashi_works_ec.dim_account` USING (account_sk)
  JOIN terminal USING (customer_id)
  JOIN buyers USING (current_id)
  WHERE order_status = 'completed' AND order_date <= DATE '2026-12-31'
    AND EXISTS (SELECT 1 FROM `${EC_PROJECT_ID}.kurashi_works_ec.fact_order_line` l WHERE l.order_id = o.order_id AND item_type = 'product')
),
purchasing AS (
  SELECT DISTINCT q.household_id
  FROM cohort q JOIN residents r USING (household_id)
  JOIN purchases USING (member_id)
  LEFT JOIN residents other ON other.member_id = r.member_id
    AND other.household_member_id != r.household_member_id
    AND other.valid_from <= start_at AND (other.valid_to IS NULL OR start_at < other.valid_to)
  WHERE r.valid_from <= start_at AND (r.valid_to IS NULL OR start_at < r.valid_to)
    AND other.member_id IS NULL AND DATE_DIFF(order_date, start_date, DAY) BETWEEN 0 AND 89
)
SELECT COUNT(*) AS households, COUNT(p.household_id) AS purchasing_households,
       100 * SAFE_DIVIDE(COUNT(p.household_id), COUNT(*)) AS purchase_pct
FROM cohort LEFT JOIN purchasing p USING (household_id)
