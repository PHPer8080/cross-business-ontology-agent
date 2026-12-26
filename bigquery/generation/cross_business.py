from datetime import datetime, timedelta

from .common import Generation, Population, midnight


def build_platform(
    config: Generation,
    shared: list[int],
    moving_ids: dict[int, str],
    ec_ids: dict[int, list[str]],
    first_seen: dict[str, datetime],
):
    rng = config.random("links")
    bilateral = set(rng.sample(shared, round(config.linked_rate * len(shared))))
    members, links = [], []
    times = config.random("membership-times")
    cutoff = midnight(config.end + timedelta(days=1))
    order = sorted(moving_ids.keys() | ec_ids.keys())
    rng.shuffle(order)
    for key in order:
        candidates = []
        if key in moving_ids:
            candidates.append(("moving", moving_ids[key]))
        if key in ec_ids:
            candidates.append(("appliance", rng.choice(ec_ids[key])))
        if key not in bilateral:
            if rng.random() < 0.20:
                continue
            candidates = [rng.choice(candidates)]
        member_id = f"U{len(members) + 1:06d}"
        first = min(first_seen[local_id] for _, local_id in candidates)
        joined = first + timedelta(seconds=times.randrange(int((cutoff - first).total_seconds())))
        members.append(dict(member_id=member_id, joined_at=joined, withdrawn_at=None))
        for business, local_id in candidates:
            start = max(joined, first_seen[local_id])
            linked = start + timedelta(seconds=times.randrange(int((cutoff - start).total_seconds())))
            links.append(
                dict(
                    member_id=member_id,
                    business=business,
                    local_id=local_id,
                    linked_at=linked,
                    unlinked_at=None,
                    unlink_reason=None,
                )
            )
    return dict(members=members, member_links=links)


def shared_purchases(config: Generation, population: Population, histories: dict):
    rng = config.random("ec-shared-orders")
    moving = population.moving
    households = {row["household_id"]: row["household_sk"] for row in moving["dim_household"]}
    resident = {
        row["household_member_id"]: households[row["household_id"]] for row in moving["bridge_household_member"]
    }
    signed = {}
    worked = {}
    for contract in moving["fact_contract"]:
        key = contract["contract_household_sk"]
        signed.setdefault(key, contract["contract_date"])
        if contract["contract_status"] == "completed":
            worked.setdefault(key, contract["work_date"])
    people = {
        r["person_id"]: resident[r["household_member_id"]]
        for r in population.poc_truth
        if r["customer_ids"] and r["household_member_id"]
    }
    starts = {key: max(config.start, histories[key][0]["registered_at"].date()) for key in people}
    eligible = [key for key, home in people.items() if home in signed and starts[key] < signed[home]]
    target = round(sum(home in signed for home in people.values()) * config.purchase_first_rate)
    prior = set(rng.sample(eligible, target))
    purchases = []
    last = config.end - timedelta(days=1)
    for key, home in people.items():
        earliest = starts[key]
        if key in prior:
            latest = signed[home] - timedelta(days=1)
            earliest = max(earliest, latest - timedelta(days=88))
        else:
            latest = last
            if home in signed:
                earliest = max(earliest, signed[home] + timedelta(days=1))
            if home in worked and worked[home] <= last and rng.random() < 0.68:
                earliest = max(earliest, worked[home])
                latest = min(latest, earliest + timedelta(days=59))
        day = earliest + timedelta(days=rng.randint(0, (latest - earliest).days))
        purchases.append((day, key))
        if day < last - timedelta(days=7) and rng.random() < 0.35:
            purchases.append((day + timedelta(days=rng.randint(7, min(90, (last - day).days))), key))
    return purchases
