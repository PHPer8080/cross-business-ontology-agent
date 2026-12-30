WITH assignments AS (
  SELECT c.contract_id, EXTRACT(MONTH FROM c.work_date) AS work_month, branch_name,
         w.worker_id, w.affiliation
  FROM `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_contract` c
  JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_branch` b ON b.branch_sk = c.service_branch_sk
  LEFT JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.fact_assignment` a USING (contract_id)
  LEFT JOIN `${MOVING_PROJECT_ID}.kurashi_works_moving.dim_worker` w ON w.worker_sk = a.worker_sk
  WHERE contract_status = 'completed' AND c.work_date BETWEEN DATE '2026-10-01' AND DATE '2026-12-31'
),
totals AS (
  SELECT branch_name,
         COUNT(DISTINCT contract_id) AS jobs,
         COUNT(DISTINCT CASE WHEN affiliation = 'internal' THEN contract_id END) AS internal_jobs,
         COUNT(DISTINCT CASE WHEN affiliation = 'internal' THEN worker_id END) AS workers,
         SAFE_DIVIDE(
           COUNT(DISTINCT CASE WHEN affiliation = 'internal' THEN contract_id END),
           COUNT(DISTINCT CASE WHEN affiliation = 'internal' THEN worker_id END)
         ) AS jobs_per_worker
  FROM assignments GROUP BY branch_name
)
SELECT 'A' AS stage, branch_name, NULL AS work_month, jobs, workers, jobs_per_worker
FROM totals
UNION ALL
SELECT 'B', branch_name, work_month,
       COUNT(DISTINCT contract_id),
       COUNT(DISTINCT CASE WHEN affiliation = 'internal' THEN worker_id END),
       NULL
FROM assignments JOIN totals USING (branch_name)
WHERE jobs_per_worker = (SELECT MAX(jobs_per_worker) FROM totals)
GROUP BY branch_name, work_month
