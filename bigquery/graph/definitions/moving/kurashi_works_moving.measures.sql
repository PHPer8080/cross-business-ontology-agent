-- fact_quote
MEASURE(COUNT(quote_id)) AS quote_count
-- fact_contract
MEASURE(SUM(IF(contract_status = 'completed', 1, 0))) AS work_count
MEASURE(SUM(IF(contract_status = 'completed', base_fee_incl_tax + option_fee_incl_tax, 0))) AS sales_incl_tax
