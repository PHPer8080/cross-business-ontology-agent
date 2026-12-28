from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from random import Random

from .common import TOKYO, Generation, Population, calendar_rows, midnight

# 広域支店は発地を担当する。料金計算では同県・管内・管外を距離の代わりに使う。
SERVICE_AREAS = {
    "北日本": "北海道 青森県 岩手県 宮城県 秋田県 山形県 福島県",
    "関東": "茨城県 栃木県 群馬県 埼玉県 千葉県 東京都 神奈川県",
    "中部": "新潟県 富山県 石川県 福井県 山梨県 長野県 岐阜県 静岡県 愛知県",
    "近畿": "三重県 滋賀県 京都府 大阪府 兵庫県 奈良県 和歌山県",
    "中国四国": "鳥取県 島根県 岡山県 広島県 山口県 徳島県 香川県 愛媛県 高知県",
    "九州沖縄": "福岡県 佐賀県 長崎県 熊本県 大分県 宮崎県 鹿児島県 沖縄県",
}
BRANCH_BY_PREFECTURE = {
    prefecture: sk for sk, area in enumerate(SERVICE_AREAS.values(), 1) for prefecture in area.split()
}


def moving_schedule(config: Generation, eligible: set[int]):
    rng = config.random("moving-schedule")
    cancelled = round(config.contracts * config.cancellation_rate)
    repeats = round(config.households * config.repeat_move_rate)
    completed_households = config.contracts - cancelled - repeats
    no_completion = config.households - completed_households
    cancel_only = no_completion // 2
    rebook = cancelled - cancel_only
    if no_completion < 2 or rebook < 0 or repeats + rebook > completed_households:
        raise ValueError("契約数と再引越し・キャンセルの配分が両立しません")
    keys = list(range(1, config.households + 1))
    rng.shuffle(keys)
    events = []
    for i, sk in enumerate(keys):
        if i < repeats:
            events.extend(((sk, "first"), (sk, "repeat")))
        elif i < repeats + rebook:
            events.extend(((sk, "cancel"), (sk, "rebook")))
        elif i < completed_households:
            events.append((sk, "completed"))
        elif i < completed_households + cancel_only:
            events.append((sk, "cancelled"))
        else:
            events.append((sk, "quote"))
    contracts = [event for event in events if event[1] != "quote"]
    corporate = set(
        rng.sample([e for e in contracts if e[0] in eligible], round(config.contracts * config.corporate_rate))
    )
    postponed = set(rng.sample(contracts, round(config.contracts * config.postponement_rate)))
    return events, corporate, postponed


def move_dates(rng: Random, earliest: date, latest: date, cancelled: bool, postponed: bool):
    delay = rng.randint(1, 9) if postponed else 0
    span = (latest - earliest).days
    if span < delay + 2:
        raise ValueError("見積から作業までの期間が不足しています")
    # 先に需要日を選び、観測初月は見積が期間内に収まる日数区分だけを使う。
    while True:
        work = earliest + timedelta(days=rng.randint(delay + 2, span))
        weight = (1.5 if work.weekday() >= 5 else 1.0) * (1.25 if work.day >= 25 else 1.0)
        weight *= 1.20 if work.month in (9, 10) else 1
        if rng.random() * 2.25 < weight:
            break
    limit = (work - earliest).days - delay
    ranges = [(lo, min(hi, limit)) for lo, hi in ((2, 7), (8, 14), (15, 30), (31, 55)) if lo <= limit]
    weights = (8, 16, 34, 42) if cancelled else (18, 24, 36, 22)
    lower, upper = rng.choices(ranges, weights[: len(ranges)])[0]
    quote = work - timedelta(days=rng.randint(lower, upper) + delay)
    original = work - timedelta(days=delay)
    signed = quote + timedelta(days=rng.randint(0, min(10, (original - quote).days - 1)))
    at = midnight(signed) + timedelta(seconds=rng.randint(9 * 3600, 20 * 3600))
    cancellation = signed + timedelta(days=rng.randint(1, (work - signed).days)) if cancelled else None
    return quote, at.astimezone(UTC), original, work, cancellation


def moving_staff(config: Generation, contracts: list[dict], start: datetime):
    rng = config.random("moving-staff")
    names = config.faker("moving-staff-names")
    branches = []
    workers = []
    assignments = []
    by_branch = {}
    for sk, region in enumerate(SERVICE_AREAS, 1):
        code = f"B{sk:02}"
        branches.append(
            dict(
                branch_sk=sk,
                branch_code=code,
                branch_name=region + "支店",
                successor_branch_code=None,
                valid_from=start,
                valid_to=None,
            )
        )
        by_branch[sk] = []
        for _ in range(14):
            worker = len(workers) + 1
            workers.append(
                dict(
                    worker_sk=worker,
                    worker_id=f"W{worker:04}",
                    worker_name=names.name(),
                    home_branch_code=code,
                    affiliation="internal",
                    valid_from=start,
                    valid_to=None,
                )
            )
            by_branch[sk].append(worker)

    partners = {branch: [] for branch in by_branch}
    used = set()
    day = None
    for contract in sorted(contracts, key=lambda row: (row["work_date"], row["contract_id"])):
        if contract["contract_status"] != "completed":
            continue
        if contract["work_date"] != day:
            day = contract["work_date"]
            used.clear()
        branch = contract["service_branch_sk"]
        crew = (2 if contract["plan_sk"] == 1 else 3) + int(rng.random() < 0.24)
        outsourced = rng.random() < 0.07
        for _ in range(crew):
            home = branch
            available = [w for w in by_branch[branch] if w not in used]
            if not outsourced and (not available or rng.random() < 0.035):
                nearby = [b for b in by_branch if abs(b - branch) == 1 and any(w not in used for w in by_branch[b])]
                if nearby:
                    home = rng.choice(nearby)
                    available = [w for w in by_branch[home] if w not in used]
            if outsourced or not available:
                home = branch
                available = [w for w in partners[branch] if w not in used]
                if not available:
                    worker = len(workers) + 1
                    partners[branch].append(worker)
                    workers.append(
                        dict(
                            worker_sk=worker,
                            worker_id=f"W{worker:04}",
                            worker_name=names.name(),
                            home_branch_code=branches[branch - 1]["branch_code"],
                            affiliation="partner",
                            valid_from=start,
                            valid_to=None,
                        )
                    )
                    available = [worker]
            worker = rng.choice(available)
            used.add(worker)
            assignments.append(
                dict(
                    contract_id=contract["contract_id"],
                    worker_sk=worker,
                    work_date=day,
                    service_branch_sk=branch,
                    home_branch_sk=home,
                )
            )
    return branches, workers, assignments


def generate_moving(config: Generation, population: Population):
    moving = population.moving
    rng = config.random("moving-dates")
    sales = config.random("moving-sales")
    routes = config.random("moving-routes")
    locations = config.faker("moving-locations")
    companies = config.faker("moving-companies")
    people = {
        row["household_member_id"]: population.people[row["person_id"]]
        for row in population.poc_truth
        if row["household_member_id"] is not None
    }
    member_keys = {row["household_member_id"]: row["member_sk"] for row in moving["dim_member"]}
    heads = {}
    adults = defaultdict(list)
    users = config.random("moving-users")
    sizes = Counter()
    for row in moving["bridge_household_member"]:
        sizes[row["household_id"]] += 1
        key = row["household_member_id"]
        if 21 <= config.start.year - people[key].birth_year <= 65:
            adults[row["household_id"]].append(key)
        if row["relationship_code"] == "01":
            heads[row["household_id"]] = row["household_member_id"]
    households = {row["household_sk"]: row for row in moving["dim_household"]}
    eligible = {sk for sk, h in households.items() if adults[h["household_id"]]}
    events, corporate, postponed = moving_schedule(config, eligible)
    quotes = []
    contracts = []
    last_move = {}
    cancelled_dates = {}

    def quote_for(sk, day, plan, amount):
        revision = sales.choices((1, 2, 3), (73, 22, 5))[0] if day > config.start else 1
        row = dict(
            quote_id=f"Q{len(quotes) + 1:06}",
            quote_date=day,
            household_sk=sk,
            plan_sk=plan,
            revision_no=revision,
            quote_amount_incl_tax=amount,
        )
        quotes.append(row)
        return row["quote_id"]

    for sk, kind in events:
        household = households[sk]
        hid = household["household_id"]
        size = sizes[hid]
        user = heads[hid]
        if (sk, kind) in corporate or (adults[hid] and users.random() < 0.30):
            user = users.choice(adults[hid])
        person = people[user]
        origin_pref = household["registered_prefecture"]
        origin = person.address
        earliest = config.start
        latest = config.end
        if kind == "first":
            latest = config.end - timedelta(days=70)
        elif kind == "repeat":
            last = last_move[sk]
            earliest = last["work_date"] + timedelta(days=35)
            origin_pref = last["destination_prefecture"]
            origin = last["destination_address"]
        elif kind == "cancel":
            latest = config.end - timedelta(days=15)
        elif kind == "rebook":
            earliest = cancelled_dates[sk] + timedelta(days=1)
            latest = min(config.end, earliest + timedelta(days=47))

        is_corporate = (sk, kind) in corporate
        cancelled = kind in ("cancel", "cancelled")
        quote, signed, original, work, cancellation = move_dates(
            rng, earliest, latest, cancelled, (sk, kind) in postponed
        )
        branch = BRANCH_BY_PREFECTURE[origin_pref]
        same_region = [p for p, b in BRANCH_BY_PREFECTURE.items() if b == branch and p != origin_pref]
        other_region = [p for p, b in BRANCH_BY_PREFECTURE.items() if b != branch]
        distance = routes.choices((0, 1, 2), (20, 30, 50) if is_corporate else (65, 23, 12))[0]
        destination_pref = (
            origin_pref if distance == 0 else routes.choice(same_region if distance == 1 else other_region)
        )
        destination = destination_pref + locations.town() + locations.chome() + locations.ban() + locations.gou()
        plan = 1 if size == 1 or (is_corporate and sales.random() < 0.25) else 2
        quoted_plan = 3 - plan if sales.random() < 0.06 else plan
        has_option = sales.random() < (0.28 if plan == 1 else 0.51)
        option = sales.choices((0, 5000, 9000, 15000, 24000), (5, 25, 35, 25, 10))[0] if has_option else 0
        peak = (1.15 if work.weekday() >= 5 else 1.0) * (1.12 if work.day >= 25 else 1.0)
        rate = (1, 1.35, 2.1)[distance] * peak * sales.triangular(0.78, 1.28, 1)
        base = round((34000 if plan == 1 else 50000 + 12000 * size) * rate / 100) * 100
        estimate = (
            round(
                (base * (1 if quoted_plan == plan else 1.65 if quoted_plan == 2 else 0.61) + option)
                * sales.uniform(0.97, 1.10)
                / 100
            )
            * 110
        )
        if kind == "quote":
            quote_for(sk, quote, quoted_plan, estimate)
            continue

        # 同じ案件の再見積は最終版だけを残す。別の依頼には新しい見積番号を振る。
        if kind == "completed" and sales.random() < (0.20 if estimate >= 100000 else 0.11):
            if quote >= config.start + timedelta(days=7):
                days = sales.randint(7, min(60, (quote - config.start).days))
                quote_for(
                    sk, quote - timedelta(days=days), quoted_plan, round(estimate * sales.uniform(1, 1.25) / 110) * 110
                )
        quote_id = quote_for(sk, quote, quoted_plan, estimate)
        company = companies.company() if is_corporate else None
        tax = (base + option) // 10
        contract = dict(
            contract_id=f"K{len(contracts) + 1:06}",
            quote_id=quote_id,
            contract_date=signed.astimezone(TOKYO).date(),
            work_date=work,
            contract_household_sk=sk,
            work_household_sk=sk,
            user_member_sk=member_keys[user],
            plan_sk=plan,
            service_branch_sk=branch,
            contracted_at=signed,
            contract_type="corporate" if is_corporate else "individual",
            contract_status="cancelled" if cancelled else "completed",
            corporation_name=company,
            contractor_name=company or person.name,
            contractor_phone=f"TEST-{sales.randrange(10**10):010d}" if company else person.phone,
            original_work_date=original,
            cancelled_date=cancellation,
            origin_address=origin,
            destination_address=destination,
            destination_prefecture=destination_pref,
            base_fee_incl_tax=base * 11 // 10,
            option_fee_incl_tax=option * 11 // 10,
            tax_amount=tax,
            has_option=has_option,
        )
        contracts.append(contract)
        if cancelled:
            cancelled_dates[sk] = cancellation
        else:
            last_move[sk] = contract
        if kind == "completed" and work <= config.end - timedelta(days=14) and sales.random() < 0.06:
            follow_up = work + timedelta(days=rng.randint(14, min(100, (config.end - work).days)))
            quote_for(sk, follow_up, plan, round(estimate * sales.uniform(0.8, 1.3) / 110) * 110)
    # 生成順は再引越し・再契約を含む世帯から始まるので、業務番号はイベントの時系列で付け直す。
    quotes.sort(key=lambda row: row["quote_date"])
    quote_ids = {}
    for number, row in enumerate(quotes, 1):
        original_id = row["quote_id"]
        row["quote_id"] = f"Q{number:06}"
        quote_ids[original_id] = row["quote_id"]
    contracts.sort(key=lambda row: row["contracted_at"])
    for number, row in enumerate(contracts, 1):
        row["contract_id"] = f"K{number:06}"
        row["quote_id"] = quote_ids[row["quote_id"]]
    branches, workers, assignments = moving_staff(config, contracts, midnight(config.start))
    moving.update(
        dim_date=list(calendar_rows(config.start, config.end)),
        dim_plan=[dict(plan_sk=1, plan_code="S", plan_name="単身"), dict(plan_sk=2, plan_code="F", plan_name="家族")],
        dim_worker=workers,
        dim_branch=branches,
        fact_quote=quotes,
        fact_contract=contracts,
        fact_assignment=assignments,
    )
    transfer_residents(config, moving)


def transfer_residents(config: Generation, moving: dict):
    rng = config.random("resident-transfers")
    homes = {r["household_sk"]: r["household_id"] for r in moving["dim_household"]}
    people = {r["member_sk"]: r for r in moving["dim_member"]}
    users = set()
    last = {}
    completed = {}
    for row in moving["fact_quote"]:
        home = homes[row["household_sk"]]
        last[home] = max(last.get(home, config.start), row["quote_date"])
    for row in moving["fact_contract"]:
        home = homes[row["contract_household_sk"]]
        users.add(people[row["user_member_sk"]]["household_member_id"])
        day = row["cancelled_date"] or row["work_date"]
        last[home] = max(last[home], day)
        if row["contract_status"] == "completed":
            completed[home] = max(completed.get(home, config.start), day)
    adults = {r["household_member_id"] for r in people.values() if config.start.year - r["birth_year"] >= 19}
    rows = moving["bridge_household_member"]
    adults.difference_update(users)
    candidates = [
        r
        for r in rows
        if r["relationship_code"] in ("03", "09")
        and r["household_member_id"] in adults
        and r["household_id"] in completed
    ]
    rng.shuffle(candidates)
    # 双方の最後の引越し取引後に同居を開始する。作業時点の世帯人数とプランは変えない。
    destinations = list(completed)
    rng.shuffle(destinations)
    used = set()
    remaining = round(config.households * config.transfer_rate)
    for row in candidates:
        if not remaining:
            break
        source = row["household_id"]
        if source in used:
            continue
        day = last[source] + timedelta(days=rng.randint(7, 45))
        if day > config.end:
            continue
        home = next((h for h in destinations if h != source and h not in used and last[h] < day), None)
        if not home:
            continue
        row["valid_to"] = midnight(day)
        rows.append(dict(row, household_id=home, valid_from=midnight(day), valid_to=None, relationship_code="09"))
        used.update((source, home))
        remaining -= 1
    if remaining:
        raise ValueError("転出入を設定できる世帯が不足しています")
