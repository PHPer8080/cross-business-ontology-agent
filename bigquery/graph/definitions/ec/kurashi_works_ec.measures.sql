-- fact_shipment_line
MEASURE(SUM(shipped_qty)) AS shipped_quantity
-- fact_return
MEASURE(SUM(refund_excl_tax)) AS refund_amount_excl_tax
