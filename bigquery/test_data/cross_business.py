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
    paired = []
    unlinked_accounts = []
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
                if key not in moving_ids and len(ec_ids[key]) == 1:
                    unlinked_accounts.append(ec_ids[key][0])
                continue
            candidates = [rng.choice(candidates)]
        member_id = f"U{len(members) + 1:06d}"
        first = min(first_seen[local_id] for _, local_id in candidates)
        joined = first + timedelta(seconds=times.randrange(int((cutoff - first).total_seconds())))
        members.append(dict(member_id=member_id, joined_at=joined, withdrawn_at=None))
        member_links = []
        for business, local_id in candidates:
            start = max(joined, first_seen[local_id])
            linked = start + timedelta(seconds=times.randrange(int((cutoff - start).total_seconds())))
            member_links.append(
                dict(
                    member_id=member_id,
                    business=business,
                    local_id=local_id,
                    linked_at=linked,
                    unlinked_at=None,
                    unlink_reason=None,
                )
            )
        if key in bilateral:
            paired.append((members[-1], member_links))
        links.extend(member_links)
    add_link_history(config, paired, unlinked_accounts, first_seen, links)
    return dict(members=members, member_links=links)


def add_link_history(config: Generation, paired, unlinked_accounts, first_seen, links):
    rng = config.random("link-history")
    cutoff = midnight(config.end + timedelta(days=1))
    corrections = round(len(paired) * config.correction_rate)
    withdrawals = round(len(paired) * config.withdrawal_rate)
    rng.shuffle(paired)
    rng.shuffle(unlinked_accounts)
    second = timedelta(seconds=1)
    candidates = iter(paired)
    while corrections:
        member, rows = next(candidates, (None, None))
        if member is None:
            raise ValueError("誤紐付けを訂正できる会員が不足しています")
        correct = next(row for row in rows if row["business"] == "appliance")
        end = correct["linked_at"]
        if member["joined_at"] + 2 * second >= end:
            continue
        # 統合による別経路もない、EC 専用の未紐付けアカウントを使う。
        wrong = next((key for key in unlinked_accounts if first_seen[key] + 2 * second < end), None)
        if wrong is None:
            continue
        unlinked_accounts.remove(wrong)
        start = max(member["joined_at"], first_seen[wrong])
        first, last = sorted(rng.sample(range(1, int((end - start).total_seconds())), 2))
        links.append(
            dict(
                correct,
                local_id=wrong,
                linked_at=start + timedelta(seconds=first),
                unlinked_at=start + timedelta(seconds=last),
                unlink_reason="misdetected",
            )
        )
        corrections -= 1

    while withdrawals:
        member, rows = next(candidates, (None, None))
        if member is None:
            raise ValueError("退会できる会員が不足しています")
        start = max(row["linked_at"] for row in rows)
        if start + second >= cutoff:
            continue
        at = start + timedelta(seconds=rng.randrange(1, int((cutoff - start).total_seconds())))
        member["withdrawn_at"] = at
        for row in rows:
            row.update(unlinked_at=at, unlink_reason="withdrawn")
        withdrawals -= 1


def resolve_link_accounts(links: list[dict], merges: list[dict]):
    # 紐付け成立後の統合は集計時に辿る。過去のリンクは書き換えない。
    by_source = {row["merged_from_id"]: row for row in merges}
    for link in links:
        if link["business"] != "appliance":
            continue
        seen = set()
        while (edge := by_source.get(link["local_id"])) and edge["merged_at"] <= link["linked_at"]:
            if link["local_id"] in seen:
                raise ValueError("アカウント統合が循環しています")
            seen.add(link["local_id"])
            link["local_id"] = edge["merged_to_id"]


def shared_purchases(config: Generation, population: Population, histories: dict):
    rng = config.random("ec-shared-orders")
    moving = population.moving
    households = {row["household_id"]: row["household_sk"] for row in moving["dim_household"]}
    # 転居は両世帯の引越し取引が終わった後。購入日の抽選には取引時の所属を使う。
    resident = {
        row["household_member_id"]: households[row["household_id"]]
        for row in moving["bridge_household_member"]
        if row["valid_from"] <= midnight(config.start)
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
        if earliest > latest:
            continue
        day = earliest + timedelta(days=rng.randint(0, (latest - earliest).days))
        purchases.append((day, key))
        if day < last - timedelta(days=7) and rng.random() < 0.35:
            purchases.append((day + timedelta(days=rng.randint(7, min(90, (last - day).days))), key))
    return purchases
