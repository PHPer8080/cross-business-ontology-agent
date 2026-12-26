from collections import defaultdict

from .common import TOKYO, midnight


def check_moving(tables):
    homes = {r["household_sk"]: r["household_id"] for r in tables["dim_household"]}
    people = {r["member_sk"]: r["household_member_id"] for r in tables["dim_member"]}
    branches = {r["branch_sk"]: r["branch_code"] for r in tables["dim_branch"]}
    workers = {r["worker_sk"]: r["home_branch_code"] for r in tables["dim_worker"]}
    quotes = {r["quote_id"]: r for r in tables["fact_quote"]}
    memberships = defaultdict(list)
    for row in tables["bridge_household_member"]:
        memberships[row["household_member_id"]].append(row)
    for key, history in memberships.items():
        history.sort(key=lambda r: r["valid_from"])
        for index, row in enumerate(history):
            end = row["valid_to"]
            if end is not None and row["valid_from"] >= end:
                raise ValueError(f"所属期間不正 {key}")
            if index and history[index - 1]["valid_to"] != row["valid_from"]:
                raise ValueError(f"転出入に重複または空白あり {key}")
    assigned = set()
    shifts = set()
    contracts = {r["contract_id"]: r for r in tables["fact_contract"]}
    for row in tables["fact_assignment"]:
        key = row["contract_id"]
        worker = row["worker_sk"]
        shift = (worker, row["work_date"])
        if shift in shifts or workers[worker] != branches[row["home_branch_sk"]]:
            raise ValueError(f"作業員の重複または所属支店の不一致 {key}")
        if any(row[col] != contracts[key][col] for col in ("work_date", "service_branch_sk")):
            raise ValueError(f"作業日または担当支店の不一致 {key}")
        assigned.add(key)
        shifts.add(shift)

    for key, row in contracts.items():
        quote = quotes[row["quote_id"]]
        day = row["contract_date"]
        complete = row["contract_status"] == "completed"
        if complete != (key in assigned):
            raise ValueError(f"M1 作業割当の過不足 {key}")
        if quote["household_sk"] != row["contract_household_sk"]:
            raise ValueError(f"見積と契約の世帯不一致 {key}")
        if (
            not (quote["quote_date"] <= day <= (row["work_date"] if complete else row["cancelled_date"]))
            or day != row["contracted_at"].astimezone(TOKYO).date()
        ):
            raise ValueError(f"P04 引越しの時系列不正 {key}")
        if row["base_fee_incl_tax"] + row["option_fee_incl_tax"] != row["tax_amount"] * 11:
            raise ValueError(f"契約料金と税額の不一致 {key}")
        points = [(row["contracted_at"], row["contract_household_sk"])]
        if complete:
            points.append((midnight(row["work_date"]), row["work_household_sk"]))
        for at, home in points:
            active = [
                r["household_id"]
                for r in memberships[people[row["user_member_sk"]]]
                if r["valid_from"] <= at and (r["valid_to"] is None or at < r["valid_to"])
            ]
            if active != [homes[home]]:
                raise ValueError(f"P02 利用者の所属不正 {key}")
