from .common import Population, midnight
from .fixtures import generate_regressions


def check_versions(case: Population):
    for tables, table, business_key, sk in (
        (case.moving, "dim_household", "household_id", "household_sk"),
        (case.moving, "dim_branch", "branch_code", "branch_sk"),
        (case.moving, "dim_worker", "worker_id", "worker_sk"),
        (case.ec, "dim_account", "customer_id", "account_sk"),
        (case.ec, "dim_product", "product_id", "product_sk"),
    ):
        rows = tables[table]
        if not rows or any(len({r[key] for r in rows}) != len(rows) for key in (business_key, sk)):
            raise ValueError(f"{table} の業務キーまたは代理キーが一意ではありません")
        if any(r["valid_to"] is not None for r in rows):
            raise ValueError(f"{table} の終了日時が設定されています")

    def require_version(rows, key, value, at):
        if not any(r[key] == value and r["valid_from"] <= at for r in rows):
            raise ValueError(f"{key}={value} は {at} 時点で参照できません")

    moving, ec = case.moving, case.ec
    for row in moving["fact_quote"]:
        require_version(moving["dim_household"], "household_sk", row["household_sk"], midnight(row["quote_date"]))
    for row in moving["fact_contract"]:
        for role in ("contract", "work"):
            day = midnight(row[f"{role}_date"])
            require_version(moving["dim_household"], "household_sk", row[f"{role}_household_sk"], day)
        require_version(moving["dim_branch"], "branch_sk", row["service_branch_sk"], midnight(row["work_date"]))
    for row in moving["fact_assignment"]:
        day = midnight(row["work_date"])
        require_version(moving["dim_worker"], "worker_sk", row["worker_sk"], day)
        for key in ("home_branch_sk", "service_branch_sk"):
            require_version(moving["dim_branch"], "branch_sk", row[key], day)
    ordered = {r["order_id"]: r["ordered_at"] for r in ec["fact_order"]}
    for table, timestamp in (
        ("fact_order", "ordered_at"),
        ("fact_order_line", None),
        ("fact_shipment_line", "shipped_at"),
        ("fact_return", "returned_at"),
    ):
        for row in ec[table]:
            at = row[timestamp] if timestamp else ordered[row["order_id"]]
            for key, dim in (("account_sk", "dim_account"), ("product_sk", "dim_product")):
                if row.get(key) is not None:
                    require_version(ec[dim], key, row[key], at)


def regression_result(case: Population, code: str):
    moving, ec = case.moving, case.ec
    contracts = moving["fact_contract"]
    orders = ec["fact_order"]
    shipments = ec["fact_shipment_line"]
    links = case.member_platform["member_links"]
    returns = ec["fact_return"]
    totals = {o["order_id"]: 0 for o in orders}
    for row in shipments:
        totals[row["order_id"]] += row["unit_price_excl_tax"] * row["shipped_qty"] - row["allocated_discount_excl_tax"]
    for row in returns:
        totals[row["order_id"]] -= row["refund_excl_tax"]
    merges = {r["merged_from_id"]: r["merged_to_id"] for r in ec["bridge_account_merge"]}

    def final_id(key):
        seen = set()
        while key in merges:
            if key in seen:
                raise ValueError("アカウント統合が循環しています")
            seen.add(key)
            key = merges[key]
        return key

    def owners(order):
        account = next(a["customer_id"] for a in ec["dim_account"] if a["account_sk"] == order["account_sk"])
        return {
            link["member_id"]
            for link in links
            if link["business"] == "appliance" and final_id(link["local_id"]) == final_id(account)
        }

    def belongs(order, contract, at, household_key="work_household_sk"):
        ids = owners(order)
        household = next(
            h["household_id"] for h in moving["dim_household"] if h["household_sk"] == contract[household_key]
        )
        residents = {
            row["household_member_id"]
            for row in moving["bridge_household_member"]
            if row["household_id"] == household
            and row["valid_from"] <= at
            and (row["valid_to"] is None or at < row["valid_to"])
        }
        return len(ids) == 1 and any(
            link["member_id"] in ids and link["business"] == "moving" and link["local_id"] in residents
            for link in links
        )

    if code.startswith("R01"):
        ids = owners(orders[0])
        return (
            final_id("C1"),
            sorted(ids),
            len(totals),
            sum(totals.values()),
            sum(totals.values()) if len(ids) != 1 else 0,
        )
    if code == "R03":
        revenue = sum(c["base_fee_incl_tax"] + c["option_fee_incl_tax"] - c["tax_amount"] for c in contracts)
        return [r["business"] for r in links], revenue, sum(totals.values()), revenue + sum(totals.values())
    if code == "R04":
        changes = {}
        for row in shipments:
            key = row["product_sk"]
            sign = {6: -1, 7: 1}[row["shipment_date"].month]
            changes[key] = changes.get(key, 0) + sign * totals[row["order_id"]]
        return changes, sum(changes.values())
    if code.startswith("R05"):
        (order,) = orders
        candidates = [
            c["contract_id"]
            for c in contracts
            if order["ordered_at"] < c["contracted_at"]
            and 0 <= (c["contract_date"] - order["order_date"]).days < 90
            and belongs(order, c, c["contracted_at"], "contract_household_sk")
        ]
        return candidates, int(bool(candidates)), len(orders)
    if code == "R07":
        return [
            (q["plan_sk"], c["plan_sk"], c["contract_status"])
            for q in moving["fact_quote"]
            for c in contracts
            if c["quote_id"] == q["quote_id"]
        ]
    if code == "R08":
        return len({r["return_id"] for r in returns}), len({r["shipment_line_id"] for r in returns}), totals
    if code == "R10":
        return [
            (
                o["order_status"],
                sum(line["ordered_qty"] for line in ec["fact_order_line"] if line["order_id"] == o["order_id"]),
                sum(r["shipped_qty"] for r in shipments if r["order_id"] == o["order_id"]),
                totals[o["order_id"]],
            )
            for o in orders
        ]

    attributed = {}
    for order in orders:
        matches = [
            c
            for c in contracts
            if c["contract_status"] == "completed"
            and 0 <= (order["order_date"] - c["work_date"]).days < 90
            and belongs(order, c, midnight(c["work_date"]))
        ]
        if matches:
            attributed[order["order_id"]] = min(matches, key=lambda c: (-c["work_date"].toordinal(), c["contract_id"]))
    if code == "R02-window":
        return sorted(attributed)
    if code.startswith("R09"):
        return {key: totals[key] for key in attributed}
    field = "contract_type" if code == "R02" else "plan_sk"

    def households(rows, group):
        return {c["work_household_sk"] for c in rows if group is None or c[field] == group}

    return {
        group: (len(households(attributed.values(), group)), len(households(contracts, group)))
        for group in [None, *(c[field] for c in contracts)]
    }


def check_regressions():
    expected = {
        "R01": ("C3", ["U1", "U2"], 1, 10000, 10000),
        "R01-duplicate": ("C3", ["U1"], 1, 10000, 0),
        "R02-window": ["O1", "O2"],
        "R02": {"corporate": (0, 1), "individual": (1, 1), None: (1, 1)},
        "R03": (["moving"], 100000, 80000, 180000),
        "R04": ({1: -100, 2: 80}, -20),
        "R05": (["K3"], 1, 1),
        "R05-transfer": ([], 0, 1),
        "R06": {1: (0, 1), 2: (1, 1), None: (1, 1)},
        "R06-empty": {1: (0, 1), 2: (0, 1), None: (0, 1)},
        "R07": [(1, 2, "completed")],
        "R08": (1, 2, {"O1": 1000}),
        "R09": {"O1": 10000},
        "R09-boundary": {"O2": 20000},
        "R10": [("completed", 3, 3, 3000), ("cancelled", 2, 0, 0)],
    }
    cases = generate_regressions()
    if cases.keys() != expected.keys():
        raise ValueError("集計ロジックの検証ケースと期待値が一致しません")
    for code, case in sorted(cases.items()):
        check_versions(case)
        actual = regression_result(case, code)
        if actual != expected[code]:
            raise ValueError(f"{code}: {actual} != {expected[code]}")
        print(f"{code} PASS")
