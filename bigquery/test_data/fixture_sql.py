import json
from datetime import date, datetime

from .fixtures import generate_regressions

FIELDS = {
    "dim_household": "household_sk household_id",
    "bridge_household_member": "household_id household_member_id valid_from valid_to",
    "member_links": "business local_id member_id",
    "dim_account": "account_sk customer_id",
    "bridge_account_merge": "merged_from_id merged_to_id",
    "fact_quote": "quote_id plan_sk",
    "fact_contract": "contract_id quote_id plan_sk contract_type contract_status contracted_at contract_date "
    "work_date contract_household_sk work_household_sk base_fee_incl_tax option_fee_incl_tax tax_amount",
    "fact_order": "order_id account_sk order_date ordered_at order_status",
    "fact_order_line": "order_id ordered_qty",
    "fact_shipment_line": "order_id shipment_line_id product_sk shipment_date "
    "unit_price_excl_tax shipped_qty allocated_discount_excl_tax",
    "fact_return": "order_id return_id shipment_line_id refund_excl_tax",
}


def literal(value):
    if isinstance(value, datetime):
        return f"TIMESTAMP '{value.isoformat()}'"
    if isinstance(value, date):
        return f"DATE '{value}'"
    return json.dumps(value, ensure_ascii=False)


def fixture_sql():
    cases = generate_regressions()
    ctes = []
    for name, fields in FIELDS.items():
        rows = []
        for code, case in cases.items():
            tables = case.moving | case.ec | case.member_platform
            for row in tables[name]:
                values = [f"'{code}' AS code", *(f"{literal(row[key])} AS {key}" for key in fields.split())]
                rows.append("STRUCT(" + ", ".join(values) + ")")
        ctes.append(f"{name} AS (SELECT * FROM UNNEST([" + ",\n".join(rows) + "]))")
    return (
        "WITH RECURSIVE "
        + ",\n".join(ctes)
        + """,
paths AS (
  SELECT code, customer_id, customer_id AS current_id FROM dim_account
  UNION ALL
  SELECT p.code, p.customer_id, m.merged_to_id FROM paths p JOIN bridge_account_merge m
    ON m.code=p.code AND m.merged_from_id=p.current_id
),
terminal AS (
  SELECT p.* FROM paths p LEFT JOIN bridge_account_merge m
    ON m.code=p.code AND m.merged_from_id=p.current_id WHERE m.merged_to_id IS NULL
),
owners AS (
  SELECT code,current_id, COUNT(DISTINCT member_id) AS n, MIN(member_id) AS uid
  FROM terminal t JOIN member_links l USING(code)
  WHERE l.business='appliance' AND l.local_id=t.customer_id GROUP BY 1,2
),
purchases AS (
  SELECT o.*, t.current_id, IFNULL(u.n,0) AS n, IF(u.n=1,u.uid,NULL) AS uid,
    IFNULL(s.amount,0)-IFNULL(r.refund,0) AS net
  FROM fact_order o JOIN dim_account USING(code,account_sk) JOIN terminal t USING(code,customer_id)
  LEFT JOIN owners u USING(code,current_id)
  LEFT JOIN (SELECT code,order_id,SUM(unit_price_excl_tax*shipped_qty-allocated_discount_excl_tax) AS amount
    FROM fact_shipment_line GROUP BY 1,2) s USING(code,order_id)
  LEFT JOIN (SELECT code,order_id,SUM(refund_excl_tax) AS refund FROM fact_return GROUP BY 1,2) r USING(code,order_id)
),
contracts AS (
  SELECT *, STARTS_WITH(code,'R05') AS reverse_path,
    IF(STARTS_WITH(code,'R05'),contract_household_sk,work_household_sk) AS household_sk,
    IF(STARTS_WITH(code,'R05'),contracted_at,TIMESTAMP(work_date,'Asia/Tokyo')) AS membership_at
  FROM fact_contract
),
matches AS (
  SELECT p.*, c.contract_id, c.contract_type, c.plan_sk, c.work_date
  FROM purchases p JOIN member_links l USING(code)
  JOIN bridge_household_member b ON b.code=p.code AND b.household_member_id=l.local_id
  JOIN dim_household h ON h.code=p.code AND h.household_id=b.household_id
  JOIN contracts c ON c.code=p.code AND c.household_sk=h.household_sk
  WHERE l.business='moving' AND l.member_id=p.uid AND p.order_status='completed'
    AND c.membership_at >= b.valid_from AND (b.valid_to IS NULL OR c.membership_at < b.valid_to)
    AND IF(c.reverse_path,p.ordered_at<c.contracted_at AND DATE_DIFF(c.contract_date,p.order_date,DAY) BETWEEN 0 AND 89,
      c.contract_status='completed' AND DATE_DIFF(p.order_date,c.work_date,DAY) BETWEEN 0 AND 89)
  QUALIFY c.reverse_path OR ROW_NUMBER() OVER(PARTITION BY p.code,p.order_id ORDER BY c.work_date DESC,c.contract_id)=1
),
results AS (
 SELECT code, CONCAT(current_id, '/', n, '/', net, '/', IF(uid IS NULL,net,0)) AS actual
   FROM purchases WHERE STARTS_WITH(code,'R01')
 UNION ALL SELECT code,STRING_AGG(contract_type) FROM matches WHERE code='R02' GROUP BY code
 UNION ALL SELECT code,STRING_AGG(order_id ORDER BY order_id) FROM matches WHERE code='R02-window' GROUP BY code
 UNION ALL SELECT code,CONCAT(n,'/',base_fee_incl_tax+option_fee_incl_tax-tax_amount,'/',net,
   '/',base_fee_incl_tax+option_fee_incl_tax-tax_amount+net)
   FROM purchases JOIN fact_contract USING(code) WHERE code='R03'
 UNION ALL SELECT code,STRING_AGG(CAST(IF(EXTRACT(MONTH FROM shipment_date)=6,-net,net) AS STRING) ORDER BY product_sk)
   FROM purchases JOIN fact_shipment_line USING(code,order_id) WHERE code='R04' GROUP BY code
 UNION ALL SELECT p.code,CONCAT(IFNULL(STRING_AGG(m.contract_id ORDER BY m.contract_id),'-'),'/',
   COUNT(DISTINCT m.current_id),'/',COUNT(DISTINCT p.current_id))
   FROM purchases p LEFT JOIN matches m USING(code,order_id)
   WHERE STARTS_WITH(p.code,'R05') GROUP BY p.code
 UNION ALL SELECT c.code,CONCAT(STRING_AGG(IF(m.order_id IS NULL,'0/1','1/1') ORDER BY c.plan_sk),',',
     COUNT(DISTINCT IF(m.order_id IS NOT NULL,c.work_household_sk,NULL)), '/', COUNT(DISTINCT c.work_household_sk))
   FROM fact_contract c LEFT JOIN matches m USING(code,contract_id) WHERE STARTS_WITH(c.code,'R06') GROUP BY c.code
 UNION ALL SELECT code,CONCAT(q.plan_sk,'/',c.plan_sk,'/',c.contract_status)
   FROM fact_contract c JOIN fact_quote q USING(code,quote_id) WHERE code='R07'
 UNION ALL SELECT code,CONCAT(COUNT(DISTINCT return_id),'/',COUNT(DISTINCT shipment_line_id),'/',MAX(net))
   FROM purchases JOIN fact_return USING(code,order_id) WHERE code='R08' GROUP BY code
 UNION ALL SELECT code,CONCAT(order_id,'/',net) FROM matches WHERE STARTS_WITH(code,'R09')
 UNION ALL SELECT code,STRING_AGG(CONCAT(order_status,'/',ordered_qty,'/',IFNULL(shipped,0),
     '/',net) ORDER BY order_id)
   FROM purchases JOIN fact_order_line USING(code,order_id)
   LEFT JOIN (SELECT code,order_id,SUM(shipped_qty) shipped FROM fact_shipment_line GROUP BY 1,2) USING(code,order_id)
   WHERE code='R10' GROUP BY code
)
SELECT code,actual FROM results ORDER BY code"""
    )


if __name__ == "__main__":
    print(fixture_sql())
