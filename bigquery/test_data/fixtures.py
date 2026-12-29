from datetime import UTC, date, datetime, timedelta

from .common import TOKYO, Person, Population, calendar_rows


def instant(month: int, day: int, hour: int = 0) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=TOKYO).astimezone(UTC)


def regression_base() -> Population:
    start = instant(6, 1)
    scd = dict(valid_from=start, valid_to=None)
    moving = dict(
        dim_household=[
            dict(
                household_sk=1,
                household_id="H1",
                registered_date=date(2026, 6, 1),
                registered_prefecture="東京都",
                **scd,
            )
        ],
        dim_member=[],
        bridge_household_member=[],
        dim_plan=[dict(plan_sk=1, plan_code="S", plan_name="単身"), dict(plan_sk=2, plan_code="F", plan_name="家族")],
        dim_branch=[dict(branch_sk=1, branch_code="B1", branch_name="中央支店", successor_branch_code=None, **scd)],
        dim_worker=[
            dict(
                worker_sk=1,
                worker_id="W1",
                worker_name="作業員甲",
                home_branch_code="B1",
                affiliation="internal",
                **scd,
            )
        ],
        fact_quote=[],
        fact_contract=[],
        fact_assignment=[],
    )
    ec = dict(
        dim_account=[],
        dim_product=[
            dict(
                product_sk=i,
                product_id=label,
                product_name=f"冷蔵庫{label}",
                category="冷蔵庫",
                brand="試験家電",
                **scd,
            )
            for i, label in enumerate(("A", "B"), 1)
        ],
        dim_coupon=[],
        bridge_account_merge=[],
        fact_order=[],
        fact_order_line=[],
        fact_shipment_line=[],
        fact_return=[],
    )
    return Population(moving, ec, dict(members=[], member_links=[]), [], {})


def add_resident(case: Population, key: int, *, accounts: tuple[int, ...], link_ec: bool = True):
    start = instant(6, 1)
    name = f"試験 太郎{key}"
    person = Person(name, 1990, f"TEST-{key:010d}", "東京都試験町")
    case.people[key] = person
    member_id = f"M{key}"
    case.moving["dim_member"].append(
        dict(member_sk=key, household_member_id=member_id, member_name=name, birth_year=person.birth_year)
    )
    case.moving["bridge_household_member"].append(
        dict(
            household_id="H1",
            household_member_id=member_id,
            valid_from=start,
            valid_to=None,
            relationship_code="01" if key == 1 else "09",
        )
    )
    customers = tuple(f"C{i}" for i in accounts)
    case.poc_truth.append(dict(person_id=key, household_member_id=member_id, customer_ids=customers))
    case.member_platform["members"].append(dict(member_id=f"U{key}", joined_at=start, withdrawn_at=None))
    add_link(case, key, "moving", member_id)
    for sk, customer in zip(accounts, customers, strict=True):
        case.ec["dim_account"].append(
            dict(
                account_sk=sk,
                customer_id=customer,
                registered_at=start,
                account_name=name,
                phone=person.phone,
                email=f"{customer}@example.invalid",
                address=person.address,
                valid_from=start,
                valid_to=None,
            )
        )
    if link_ec and customers:
        add_link(case, key, "appliance", customers[0])


def add_link(case: Population, key: int, business: str, local_id: str):
    case.member_platform["member_links"].append(
        dict(
            member_id=f"U{key}",
            business=business,
            local_id=local_id,
            linked_at=instant(6, 2),
            unlinked_at=None,
            unlink_reason=None,
        )
    )


def add_move(case: Population, signed: datetime, work: date, *, corporate=False, plan=1, quote_plan=None):
    moving = case.moving
    number = len(moving["fact_quote"]) + 1
    day = signed.astimezone(TOKYO).date()
    company = "試験商事" if corporate else None
    moving["fact_quote"].append(
        dict(
            quote_id=f"Q{number}",
            quote_date=day,
            household_sk=1,
            plan_sk=quote_plan or plan,
            revision_no=1,
            quote_amount_incl_tax=110000,
        )
    )
    moving["fact_contract"].append(
        dict(
            contract_id=f"K{number}",
            quote_id=f"Q{number}",
            contract_date=day,
            work_date=work,
            contract_household_sk=1,
            work_household_sk=1,
            user_member_sk=1,
            plan_sk=plan,
            service_branch_sk=1,
            contracted_at=signed,
            contract_type="corporate" if corporate else "individual",
            contract_status="completed",
            corporation_name=company,
            contractor_name=company or case.people[1].name,
            contractor_phone="TEST-CORP" if corporate else case.people[1].phone,
            original_work_date=work,
            cancelled_date=None,
            origin_address=case.people[1].address,
            destination_address="千葉県試験町",
            destination_prefecture="千葉県",
            base_fee_incl_tax=110000,
            option_fee_incl_tax=0,
            tax_amount=10000,
            has_option=False,
        )
    )
    moving["fact_assignment"].append(
        dict(contract_id=f"K{number}", worker_sk=1, work_date=work, service_branch_sk=1, home_branch_sk=1)
    )


def add_order(case: Population, at: datetime, price: int, *, account=1, product=1, parts=(1,), cancelled=False):
    ec = case.ec
    oid = f"O{len(ec['fact_order']) + 1}"
    day = at.astimezone(TOKYO).date()
    ec["fact_order"].append(
        dict(
            order_id=oid,
            order_date=day,
            account_sk=account,
            coupon_sk=None,
            ordered_at=at,
            order_status="cancelled" if cancelled else "completed",
            guest_email=None,
            shipping_fee_excl_tax=0,
            coupon_discount_excl_tax=0,
            point_discount_excl_tax=0,
        )
    )
    ec["fact_order_line"].append(
        dict(
            order_id=oid,
            line_no=1,
            order_date=day,
            account_sk=account,
            product_sk=product,
            item_type="product",
            service_code=None,
            ordered_qty=sum(parts),
            unit_price_excl_tax=price,
        )
    )
    if cancelled:
        return
    for i, qty in enumerate(parts, 1):
        shipped = at + timedelta(days=i)
        ec["fact_shipment_line"].append(
            dict(
                shipment_line_id=f"{oid}-L{i}",
                shipment_id=f"{oid}-S{i}",
                order_id=oid,
                line_no=1,
                shipment_date=shipped.astimezone(TOKYO).date(),
                account_sk=account,
                product_sk=product,
                shipped_at=shipped,
                item_type="product",
                service_code=None,
                shipped_qty=qty,
                unit_price_excl_tax=price,
                allocated_discount_excl_tax=0,
            )
        )


def generate_regressions() -> dict[str, Population]:
    cases = {f"R{i:02}": regression_base() for i in range(1, 11)}
    for code, case in cases.items():
        accounts = (1, 2, 3) if code == "R01" else (1,)
        add_resident(case, 1, accounts=accounts, link_ec=code != "R03")

    conflict = cases["R01"]
    add_resident(conflict, 2, accounts=())
    add_link(conflict, 2, "appliance", "C2")
    conflict.ec["bridge_account_merge"] = [
        dict(merged_from_id="C1", merged_to_id="C2", merged_at=instant(6, 10)),
        dict(merged_from_id="C2", merged_to_id="C3", merged_at=instant(6, 11)),
    ]
    add_order(conflict, instant(6, 5), 10000)
    duplicate = regression_base()
    add_resident(duplicate, 1, accounts=(1, 2, 3))
    add_link(duplicate, 1, "appliance", "C2")
    duplicate.ec["bridge_account_merge"] = [dict(row) for row in conflict.ec["bridge_account_merge"]]
    add_order(duplicate, instant(6, 5), 10000)
    cases["R01-duplicate"] = duplicate

    add_move(cases["R02"], instant(6, 3), date(2026, 6, 15), corporate=True)
    add_move(cases["R02"], instant(6, 25), date(2026, 7, 1))
    add_order(cases["R02"], instant(7, 15), 20000)
    window = regression_base()
    add_resident(window, 1, accounts=(1,))
    add_move(window, instant(6, 3), date(2026, 6, 15))
    for offset in (0, 89, 90, 91):
        add_order(window, instant(6, 15, 12) + timedelta(days=offset), 10000)
    cases["R02-window"] = window
    add_move(cases["R03"], instant(6, 3), date(2026, 6, 15))
    add_order(cases["R03"], instant(7, 5), 80000)
    add_order(cases["R04"], instant(6, 30) - timedelta(seconds=1), 100)
    add_order(cases["R04"], instant(6, 30), 80, product=2)
    # 購入者と成約者を分け、成約時点の世帯所属で判定する。
    transfer = cases["R05-transfer"] = regression_base()
    add_resident(transfer, 1, accounts=())
    for case in (cases["R05"], transfer):
        add_resident(case, 2, accounts=(2,))
        add_order(case, instant(6, 20, 20), 30000, account=2)
        case.moving["bridge_household_member"][1]["valid_to"] = instant(6, 21)
    add_move(transfer, instant(6, 21), date(2026, 6, 28))
    for hour, day in ((9, 21), (20, 24), (21, 28)):
        add_move(cases["R05"], instant(6, 20, hour), date(2026, 6, day))

    cases["R06-empty"] = regression_base()
    add_resident(cases["R06-empty"], 1, accounts=(1,))
    for code in ("R06", "R06-empty"):
        add_resident(cases[code], 2, accounts=())
        cases[code].moving["bridge_household_member"][1]["valid_from"] = instant(6, 20)
        add_move(cases[code], instant(6, 2), date(2026, 6, 10))
        add_move(cases[code], instant(6, 21), date(2026, 7, 1), plan=2)
    add_order(cases["R06"], instant(7, 15), 20000)
    add_resident(cases["R07"], 2, accounts=())
    add_move(cases["R07"], instant(6, 3), date(2026, 6, 15), plan=2, quote_plan=1)

    add_order(cases["R08"], instant(6, 10), 1000, parts=(1, 2))
    ec = cases["R08"].ec
    for i, line in enumerate(ec["fact_shipment_line"], 1):
        ec["fact_return"].append(
            dict(
                return_line_id=f"T{i}",
                return_id="T",
                shipment_line_id=line["shipment_line_id"],
                order_id=line["order_id"],
                return_date=date(2026, 6, 20),
                account_sk=1,
                product_sk=1,
                returned_at=instant(6, 20),
                return_type="refund",
                returned_qty=1,
                refund_excl_tax=1000,
            )
        )

    cases["R09-boundary"] = regression_base()
    add_resident(cases["R09-boundary"], 1, accounts=(1,))
    for code, change in (("R09", instant(7, 2)), ("R09-boundary", instant(7, 1))):
        case = cases[code]
        add_resident(case, 2, accounts=(2,))
        add_resident(case, 3, accounts=(3,))
        affiliations = case.moving["bridge_household_member"]
        affiliations[1]["valid_to"] = change
        affiliations[2]["valid_from"] = change
        add_move(case, instant(6, 15), date(2026, 7, 1), plan=2)
        add_order(case, instant(7, 5), 10000, account=2)
        add_order(case, instant(7, 6), 20000, account=3)

    add_order(cases["R10"], instant(6, 10), 1000, parts=(1, 2))
    add_order(cases["R10"], instant(6, 11), 1000, parts=(2,), cancelled=True)
    for case in cases.values():
        for tables in (case.moving, case.ec):
            tables["dim_date"] = list(calendar_rows(date(2026, 6, 1), date(2026, 12, 31)))
    return cases
