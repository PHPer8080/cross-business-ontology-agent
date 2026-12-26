import hashlib
import json
import re
from pathlib import Path

from . import Generation, generate_ec, generate_moving, generate_population
from .quality_ec import check_ec
from .quality_members import check_members
from .quality_moving import check_moving

ROW_KEYS = {
    "dim_date": ("calendar_date",),
    "dim_household": ("household_sk",),
    "dim_member": ("member_sk",),
    "dim_plan": ("plan_sk",),
    "dim_worker": ("worker_sk",),
    "dim_branch": ("branch_sk",),
    "fact_quote": ("quote_id",),
    "fact_contract": ("contract_id",),
    "dim_account": ("account_sk",),
    "dim_product": ("product_sk",),
    "dim_coupon": ("coupon_sk",),
    "bridge_account_merge": ("merged_from_id",),
    "fact_order": ("order_id",),
    "fact_shipment_line": ("shipment_line_id",),
    "fact_return": ("return_line_id",),
    "members": ("member_id",),
    "poc_truth": ("person_id",),
    "bridge_household_member": ("household_id", "household_member_id", "valid_from"),
    "fact_assignment": ("contract_id", "worker_sk"),
    "fact_order_line": ("order_id", "line_no"),
    "member_links": ("member_id", "business", "local_id", "linked_at"),
}


def check_keys(table, rows):
    keys = ROW_KEYS[table]
    if len({tuple(row[col] for col in keys) for row in rows}) != len(rows):
        raise ValueError(f"{table} のキー重複 {keys}")


def check_tables(target, tables):
    ddl = next((Path(__file__).parents[1] / "definitions" / target).glob("*.sql")).read_text()
    definitions = dict(re.findall(r"CREATE TABLE `[^`]+\.(\w+)` \((.*?)\n\)", ddl, re.S))
    if not definitions or definitions.keys() != tables.keys():
        raise ValueError(f"{target} のテーブル一覧が DDL と不一致")
    for table, body in definitions.items():
        fields = re.findall(r"^  (\w+) \w+( NOT NULL)? OPTIONS", body, re.M)
        columns = [key for key, _ in fields]
        required = [key for key, flag in fields if flag]
        if not tables[table]:
            raise ValueError(f"{table} が空")
        check_keys(table, tables[table])
        for i, row in enumerate(tables[table], 1):
            if list(row) != columns or any(row[key] is None for key in required):
                raise ValueError(f"{table} の {i} 行目で列順または必須値が不正")


def main():
    config = Generation()
    population = generate_population(config)
    generate_moving(config, population)
    generate_ec(config, population)
    print(f"{config.version} seed={config.seed}")
    for target, tables in (("moving", population.moving), ("ec", population.ec)):
        check_tables(target, tables)
    check_moving(population.moving)
    check_ec(population.ec)
    for name, rows in population.member_platform.items():
        check_keys(name, rows)
    check_keys("poc_truth", population.poc_truth)
    check_members(config, population)
    for target, tables in (
        ("moving", population.moving),
        ("ec", population.ec),
        ("platform", population.member_platform),
        ("truth", {"poc_truth": population.poc_truth}),
    ):
        for name, rows in tables.items():
            data = json.dumps(rows, default=str, separators=(",", ":")).encode()
            print(target, name, len(rows), hashlib.sha256(data).hexdigest())


if __name__ == "__main__":
    main()
