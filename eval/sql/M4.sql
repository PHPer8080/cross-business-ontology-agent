SELECT branch_name, 100 * SAFE_DIVIDE(COUNTIF(has_option), COUNT(*)) AS option_pct,
       SUM(option_fee_incl_tax) AS option_sales
FROM `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_contract` c
JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_branch` b ON b.branch_sk = c.service_branch_sk
WHERE contract_status = 'completed' AND work_date BETWEEN DATE '2026-10-01' AND DATE '2026-12-31'
GROUP BY branch_name
