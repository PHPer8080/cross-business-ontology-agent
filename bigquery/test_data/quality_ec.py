from collections import Counter, defaultdict
from fractions import Fraction

from .common import TOKYO


def check_discounts(order, shipments):
    discount = order["coupon_discount_excl_tax"] + order["point_discount_excl_tax"]
    amounts = {r["shipment_line_id"]: r["shipped_qty"] * r["unit_price_excl_tax"] for r in shipments}
    total = sum(amounts.values())
    if not 0 <= discount <= total or total <= 0:
        raise ValueError(f"P05 値引き額不正 {order['order_id']}")
    # 生成側の配賦関数を使わず、正確な分数で端数の順位を求める。
    shares = {key: Fraction(amount * discount, total) for key, amount in amounts.items()}
    remainder = discount - sum(map(int, shares.values()))
    extra = set(sorted(shares, key=lambda key: (-(shares[key] % 1), key))[:remainder])
    for row in shipments:
        key = row["shipment_line_id"]
        if row["allocated_discount_excl_tax"] != int(shares[key]) + (key in extra):
            raise ValueError(f"P05 配賦不一致 {key}")


def check_ec(tables):
    accounts = {r["account_sk"]: r for r in tables["dim_account"]}
    orders = {r["order_id"]: r for r in tables["fact_order"]}
    lines = {(r["order_id"], r["line_no"]): r for r in tables["fact_order_line"]}
    shipments = {r["shipment_line_id"]: r for r in tables["fact_shipment_line"]}
    by_order = defaultdict(list)
    shipped = Counter()
    if orders.keys() != {key for key, _ in lines}:
        raise ValueError("P03 注文明細の欠落または孤立")
    for row in shipments.values():
        key = row["order_id"]
        order = orders[key]
        line = (key, row["line_no"])
        if (
            line not in lines
            or row["shipped_qty"] <= 0
            or any(
                row[col] != lines[line][col]
                for col in ("account_sk", "product_sk", "service_code", "unit_price_excl_tax")
            )
        ):
            raise ValueError(f"P03 出荷元明細の不一致 {line}")
        if (
            row["shipped_at"] < order["ordered_at"]
            or row["shipped_at"].astimezone(TOKYO).date() != row["shipment_date"]
        ):
            raise ValueError(f"P04 出荷時刻不正 {key}")
        shipped[line] += row["shipped_qty"]
        by_order[key].append(row)
    for line, row in lines.items():
        order = orders[line[0]]
        expected = row["ordered_qty"] if order["order_status"] == "completed" else 0
        if (
            row["ordered_qty"] <= 0
            or shipped[line] != expected
            or any(row[col] != order[col] for col in ("account_sk", "order_date"))
        ):
            raise ValueError(f"P03 出荷数量または注文との不一致 {line}")
    for key, order in orders.items():
        account = order["account_sk"]
        if (account is not None and accounts[account]["registered_at"] > order["ordered_at"]) or order[
            "ordered_at"
        ].astimezone(TOKYO).date() != order["order_date"]:
            raise ValueError(f"P04 注文時刻不正 {key}")
        if by_order[key]:
            check_discounts(order, by_order[key])

    returned = Counter()
    refunded = Counter()
    for row in tables["fact_return"]:
        key = row["shipment_line_id"]
        sale = shipments[key]
        if row["returned_at"] < sale["shipped_at"] or row["returned_at"].astimezone(TOKYO).date() != row["return_date"]:
            raise ValueError(f"P04 返品時刻不正 {key}")
        if sale["product_sk"] is None or any(row[col] != sale[col] for col in ("account_sk", "order_id", "product_sk")):
            raise ValueError(f"返品元出荷の不一致 {key}")
        returned[key] += row["returned_qty"]
        refunded[key] += row["refund_excl_tax"]
        net = sale["shipped_qty"] * sale["unit_price_excl_tax"] - sale["allocated_discount_excl_tax"]
        if (
            row["returned_qty"] <= 0
            or returned[key] > sale["shipped_qty"]
            or row["refund_excl_tax"] < 0
            or refunded[key] > net
            or (row["return_type"] == "exchange" and row["refund_excl_tax"])
        ):
            raise ValueError(f"返品数量または返金額不正 {key}")
