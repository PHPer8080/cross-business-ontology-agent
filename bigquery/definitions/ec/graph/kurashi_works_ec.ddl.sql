CREATE PROPERTY GRAPH `${PROJECT_ID}.kurashi_works_ec.kurashi_works_ec_graph`
  NODE TABLES (
    `${PROJECT_ID}.kurashi_works_ec.dim_account` AS dim_account
      KEY (account_sk)
      LABEL dim_account PROPERTIES (
        account_sk,
        customer_id,
        registered_at,
        valid_from,
        valid_to
      ),
    `${PROJECT_ID}.kurashi_works_ec.dim_coupon` AS dim_coupon
      KEY (coupon_sk)
      LABEL dim_coupon PROPERTIES (
        campaign_name,
        coupon_code,
        coupon_sk,
        end_date,
        start_date
      ),
    `${PROJECT_ID}.kurashi_works_ec.dim_date` AS dim_date
      KEY (calendar_date)
      LABEL dim_date PROPERTIES (
        calendar_date,
        day_of_week,
        month,
        month_start_date,
        year
      ),
    `${PROJECT_ID}.kurashi_works_ec.dim_product` AS dim_product
      KEY (product_sk)
      LABEL dim_product PROPERTIES (
        brand,
        category,
        valid_from AS dim_product_valid_from,
        valid_to AS dim_product_valid_to,
        product_id,
        product_name,
        product_sk
      ),
    `${PROJECT_ID}.kurashi_works_ec.fact_order` AS fact_order
      KEY (order_id)
      LABEL fact_order PROPERTIES (
        coupon_discount_excl_tax,
        account_sk AS fact_order_account_sk,
        coupon_sk AS fact_order_coupon_sk,
        order_date,
        order_id,
        order_status,
        ordered_at,
        point_discount_excl_tax,
        shipping_fee_excl_tax
      ),
    `${PROJECT_ID}.kurashi_works_ec.fact_order_line` AS fact_order_line
      KEY (order_id, line_no)
      LABEL fact_order_line PROPERTIES (
        account_sk AS fact_order_line_account_sk,
        order_date AS fact_order_line_order_date,
        order_id AS fact_order_line_order_id,
        product_sk AS fact_order_line_product_sk,
        item_type,
        line_no,
        ordered_qty,
        service_code,
        unit_price_excl_tax
      ),
    `${PROJECT_ID}.kurashi_works_ec.fact_return` AS fact_return
      KEY (return_line_id)
      LABEL fact_return PROPERTIES (
        account_sk AS fact_return_account_sk,
        order_id AS fact_return_order_id,
        product_sk AS fact_return_product_sk,
        shipment_line_id AS fact_return_shipment_line_id,
        refund_excl_tax,
        return_date,
        return_id,
        return_line_id,
        return_type,
        returned_at,
        returned_qty,
        MEASURE(SUM(refund_excl_tax)) AS refund_amount_excl_tax
      ),
    `${PROJECT_ID}.kurashi_works_ec.fact_shipment_line` AS fact_shipment_line
      KEY (shipment_line_id)
      LABEL fact_shipment_line PROPERTIES (
        allocated_discount_excl_tax,
        account_sk AS fact_shipment_line_account_sk,
        item_type AS fact_shipment_line_item_type,
        line_no AS fact_shipment_line_line_no,
        order_id AS fact_shipment_line_order_id,
        product_sk AS fact_shipment_line_product_sk,
        service_code AS fact_shipment_line_service_code,
        unit_price_excl_tax AS fact_shipment_line_unit_price_excl_tax,
        shipment_date,
        shipment_id,
        shipment_line_id,
        shipped_at,
        shipped_qty,
        MEASURE(SUM(shipped_qty)) AS shipped_quantity
      )
  )
  EDGE TABLES (
    `${PROJECT_ID}.kurashi_works_ec.fact_order_line` AS line_of_order
      KEY (order_id, line_no)
      SOURCE KEY (order_id, line_no) REFERENCES fact_order_line (order_id, line_no)
      DESTINATION KEY (order_id) REFERENCES fact_order (order_id)
      LABEL line_of_order PROPERTIES (order_id, line_no),
    `${PROJECT_ID}.kurashi_works_ec.bridge_account_merge` AS merged_into
      KEY (merged_from_id)
      SOURCE KEY (merged_from_id) REFERENCES dim_account (customer_id)
      DESTINATION KEY (merged_to_id) REFERENCES dim_account (customer_id)
      LABEL merged_into PROPERTIES (merged_at, merged_from_id),
    `${PROJECT_ID}.kurashi_works_ec.fact_order` AS ordered_by
      KEY (order_id)
      SOURCE KEY (order_id) REFERENCES fact_order (order_id)
      DESTINATION KEY (account_sk) REFERENCES dim_account (account_sk)
      LABEL ordered_by PROPERTIES (order_id),
    `${PROJECT_ID}.kurashi_works_ec.fact_order` AS ordered_on
      KEY (order_id)
      SOURCE KEY (order_id) REFERENCES fact_order (order_id)
      DESTINATION KEY (order_date) REFERENCES dim_date (calendar_date)
      LABEL ordered_on PROPERTIES (order_id),
    `${PROJECT_ID}.kurashi_works_ec.fact_order_line` AS ordered_product
      KEY (order_id, line_no)
      SOURCE KEY (order_id, line_no) REFERENCES fact_order_line (order_id, line_no)
      DESTINATION KEY (product_sk) REFERENCES dim_product (product_sk)
      LABEL ordered_product PROPERTIES (order_id, line_no),
    `${PROJECT_ID}.kurashi_works_ec.fact_return` AS returned_on
      KEY (return_line_id)
      SOURCE KEY (return_line_id) REFERENCES fact_return (return_line_id)
      DESTINATION KEY (return_date) REFERENCES dim_date (calendar_date)
      LABEL returned_on PROPERTIES (return_line_id),
    `${PROJECT_ID}.kurashi_works_ec.fact_return` AS returns_shipment_line
      KEY (return_line_id)
      SOURCE KEY (return_line_id) REFERENCES fact_return (return_line_id)
      DESTINATION KEY (shipment_line_id) REFERENCES fact_shipment_line (shipment_line_id)
      LABEL returns_shipment_line PROPERTIES (return_line_id),
    `${PROJECT_ID}.kurashi_works_ec.fact_shipment_line` AS shipped_on
      KEY (shipment_line_id)
      SOURCE KEY (shipment_line_id) REFERENCES fact_shipment_line (shipment_line_id)
      DESTINATION KEY (shipment_date) REFERENCES dim_date (calendar_date)
      LABEL shipped_on PROPERTIES (shipment_line_id),
    `${PROJECT_ID}.kurashi_works_ec.fact_shipment_line` AS shipped_product
      KEY (shipment_line_id)
      SOURCE KEY (shipment_line_id) REFERENCES fact_shipment_line (shipment_line_id)
      DESTINATION KEY (product_sk) REFERENCES dim_product (product_sk)
      LABEL shipped_product PROPERTIES (shipment_line_id),
    `${PROJECT_ID}.kurashi_works_ec.fact_shipment_line` AS ships_order_line
      KEY (shipment_line_id)
      SOURCE KEY (shipment_line_id) REFERENCES fact_shipment_line (shipment_line_id)
      DESTINATION KEY (order_id, line_no) REFERENCES fact_order_line (order_id, line_no)
      LABEL ships_order_line PROPERTIES (shipment_line_id),
    `${PROJECT_ID}.kurashi_works_ec.fact_order` AS uses_coupon
      KEY (order_id)
      SOURCE KEY (order_id) REFERENCES fact_order (order_id)
      DESTINATION KEY (coupon_sk) REFERENCES dim_coupon (coupon_sk)
      LABEL uses_coupon PROPERTIES (order_id)
  );
