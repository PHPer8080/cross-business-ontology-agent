CREATE PROPERTY GRAPH `${PROJECT_ID}.kurashi_works_moving.kurashi_works_moving_graph`
  NODE TABLES (
    `${PROJECT_ID}.kurashi_works_moving.dim_branch` AS dim_branch
      KEY (branch_sk)
      LABEL dim_branch PROPERTIES (
        branch_code,
        branch_name,
        branch_sk,
        valid_from AS branch_valid_from,
        valid_to AS branch_valid_to,
        successor_branch_code
      ),
    `${PROJECT_ID}.kurashi_works_moving.dim_date` AS dim_date
      KEY (calendar_date)
      LABEL dim_date PROPERTIES (
        calendar_date,
        day_of_week,
        month,
        month_start_date,
        year
      ),
    `${PROJECT_ID}.kurashi_works_moving.dim_household` AS dim_household
      KEY (household_sk)
      LABEL dim_household PROPERTIES (
        household_id,
        household_sk,
        registered_date,
        registered_prefecture,
        valid_from,
        valid_to
      ),
    `${PROJECT_ID}.kurashi_works_moving.dim_member` AS dim_member
      KEY (member_sk)
      LABEL dim_member PROPERTIES (birth_year, household_member_id, member_sk),
    `${PROJECT_ID}.kurashi_works_moving.dim_plan` AS dim_plan
      KEY (plan_sk)
      LABEL dim_plan PROPERTIES (plan_code, plan_name, plan_sk),
    `${PROJECT_ID}.kurashi_works_moving.dim_worker` AS dim_worker
      KEY (worker_sk)
      LABEL dim_worker PROPERTIES (
        affiliation,
        home_branch_code,
        worker_id,
        worker_sk,
        valid_from AS worker_valid_from,
        valid_to AS worker_valid_to
      ),
    `${PROJECT_ID}.kurashi_works_moving.fact_contract` AS fact_contract
      KEY (contract_id)
      LABEL fact_contract PROPERTIES (
        base_fee_incl_tax,
        cancelled_date,
        contract_date,
        contract_household_sk,
        contract_id,
        plan_sk AS contract_plan_sk,
        quote_id AS contract_quote_id,
        contract_status,
        contract_type,
        contracted_at,
        destination_prefecture,
        has_option,
        option_fee_incl_tax,
        original_work_date,
        service_branch_sk,
        tax_amount,
        user_member_sk,
        work_date,
        work_household_sk,
        MEASURE(SUM(IF(contract_status = 'completed', 1, 0))) AS work_count,
        MEASURE(SUM(IF(contract_status = 'completed', base_fee_incl_tax + option_fee_incl_tax, 0))) AS sales_incl_tax
      ),
    `${PROJECT_ID}.kurashi_works_moving.fact_quote` AS fact_quote
      KEY (quote_id)
      LABEL fact_quote PROPERTIES (
        quote_amount_incl_tax,
        quote_date,
        household_sk AS quote_household_sk,
        quote_id,
        plan_sk AS quote_plan_sk,
        revision_no,
        MEASURE(COUNT(quote_id)) AS quote_count
      )
  )
  EDGE TABLES (
    `${PROJECT_ID}.kurashi_works_moving.bridge_household_member` AS bridge_household_member
      KEY (household_id, household_member_id, valid_from)
      SOURCE KEY (household_id) REFERENCES dim_household (household_id)
      DESTINATION KEY (household_member_id) REFERENCES dim_member (household_member_id)
      LABEL bridge_household_member PROPERTIES (
        valid_from,
        valid_to,
        relationship_code
      ),
    `${PROJECT_ID}.kurashi_works_moving.fact_contract` AS contract_to_contract_household
      KEY (contract_id)
      SOURCE KEY (contract_id) REFERENCES fact_contract (contract_id)
      DESTINATION KEY (contract_household_sk) REFERENCES dim_household (household_sk)
      LABEL contract_to_contract_household PROPERTIES (contract_id),
    `${PROJECT_ID}.kurashi_works_moving.fact_contract` AS contract_to_plan
      KEY (contract_id)
      SOURCE KEY (contract_id) REFERENCES fact_contract (contract_id)
      DESTINATION KEY (plan_sk) REFERENCES dim_plan (plan_sk)
      LABEL contract_to_plan PROPERTIES (contract_id),
    `${PROJECT_ID}.kurashi_works_moving.fact_contract` AS contract_to_quote
      KEY (contract_id)
      SOURCE KEY (contract_id) REFERENCES fact_contract (contract_id)
      DESTINATION KEY (quote_id) REFERENCES fact_quote (quote_id)
      LABEL contract_to_quote PROPERTIES (contract_id),
    `${PROJECT_ID}.kurashi_works_moving.fact_contract` AS contract_to_service_branch
      KEY (contract_id)
      SOURCE KEY (contract_id) REFERENCES fact_contract (contract_id)
      DESTINATION KEY (service_branch_sk) REFERENCES dim_branch (branch_sk)
      LABEL contract_to_service_branch PROPERTIES (contract_id),
    `${PROJECT_ID}.kurashi_works_moving.fact_contract` AS contract_to_user_member
      KEY (contract_id)
      SOURCE KEY (contract_id) REFERENCES fact_contract (contract_id)
      DESTINATION KEY (user_member_sk) REFERENCES dim_member (member_sk)
      LABEL contract_to_user_member PROPERTIES (contract_id),
    `${PROJECT_ID}.kurashi_works_moving.fact_contract` AS contract_to_work_date
      KEY (contract_id)
      SOURCE KEY (contract_id) REFERENCES fact_contract (contract_id)
      DESTINATION KEY (work_date) REFERENCES dim_date (calendar_date)
      LABEL contract_to_work_date PROPERTIES (contract_id),
    `${PROJECT_ID}.kurashi_works_moving.fact_contract` AS contract_to_work_household
      KEY (contract_id)
      SOURCE KEY (contract_id) REFERENCES fact_contract (contract_id)
      DESTINATION KEY (work_household_sk) REFERENCES dim_household (household_sk)
      LABEL contract_to_work_household PROPERTIES (contract_id),
    `${PROJECT_ID}.kurashi_works_moving.fact_assignment` AS fact_assignment
      KEY (contract_id, worker_sk)
      SOURCE KEY (contract_id) REFERENCES fact_contract (contract_id)
      DESTINATION KEY (worker_sk) REFERENCES dim_worker (worker_sk)
      LABEL fact_assignment PROPERTIES (
        work_date,
        service_branch_sk,
        home_branch_sk
      ),
    `${PROJECT_ID}.kurashi_works_moving.fact_quote` AS quote_to_household
      KEY (quote_id)
      SOURCE KEY (quote_id) REFERENCES fact_quote (quote_id)
      DESTINATION KEY (household_sk) REFERENCES dim_household (household_sk)
      LABEL quote_to_household PROPERTIES (quote_id),
    `${PROJECT_ID}.kurashi_works_moving.fact_quote` AS quote_to_plan
      KEY (quote_id)
      SOURCE KEY (quote_id) REFERENCES fact_quote (quote_id)
      DESTINATION KEY (plan_sk) REFERENCES dim_plan (plan_sk)
      LABEL quote_to_plan PROPERTIES (quote_id),
    `${PROJECT_ID}.kurashi_works_moving.fact_quote` AS quote_to_quote_date
      KEY (quote_id)
      SOURCE KEY (quote_id) REFERENCES fact_quote (quote_id)
      DESTINATION KEY (quote_date) REFERENCES dim_date (calendar_date)
      LABEL quote_to_quote_date PROPERTIES (quote_id)
  );
