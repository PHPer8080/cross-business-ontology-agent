from collections import Counter, defaultdict
from datetime import timedelta

from .common import Generation, Population, midnight


def check_members(config: Generation, population: Population):
    truth = population.poc_truth
    people = {r["household_member_id"]: r["person_id"] for r in truth if r["household_member_id"]}
    owners = {key: r["person_id"] for r in truth for key in r["customer_ids"]}
    registered = {r["customer_id"]: r["registered_at"] for r in population.ec["dim_account"]}
    if registered.keys() != owners.keys() or people.keys() != {
        r["household_member_id"] for r in population.moving["dim_member"]
    }:
        raise ValueError("人物対応と事業別 ID が不一致")
    merges = {}
    retired = {}
    for row in population.ec["bridge_account_merge"]:
        source, target = row["merged_from_id"], row["merged_to_id"]
        if owners[source] != owners[target] or max(registered[source], registered[target]) > row["merged_at"]:
            raise ValueError(f"統合先の人物または時刻不正 {source}")
        merges[source] = target
        retired[source] = row["merged_at"]
    for key in merges:
        path = set()
        while key in merges:
            if key in path:
                raise ValueError(f"統合の循環 {key}")
            path.add(key)
            key = merges[key]

    cutoff = midnight(config.end + timedelta(days=1))
    members = {r["member_id"]: r for r in population.member_platform["members"]}
    first_seen = registered.copy()
    for row in population.moving["bridge_household_member"]:
        key = row["household_member_id"]
        first_seen[key] = min(first_seen.get(key, cutoff), row["valid_from"])
    histories = defaultdict(dict)
    corrections = []
    for row in population.member_platform["member_links"]:
        key = row["member_id"]
        member = members[key]
        local = row["local_id"]
        if local in retired and retired[local] <= row["linked_at"]:
            raise ValueError(f"統合後の旧 ID への新規紐付け {key}")
        start = max(first_seen[local], member["joined_at"])
        end = row["unlinked_at"]
        if not start <= row["linked_at"] < (end or cutoff) or (end and end >= cutoff):
            raise ValueError(f"紐付け期間不正 {key}")
        business = row["business"]
        person = {"moving": people, "appliance": owners}[business][local]
        if row["unlink_reason"] == "misdetected":
            corrections.append(row)
            continue
        if end != member["withdrawn_at"] or row["unlink_reason"] != ("withdrawn" if end else None):
            raise ValueError(f"退会履歴不正 {key}")
        if business in histories[key]:
            raise ValueError(f"同一事業の紐付け重複 {key}")
        histories[key][business] = (person, row["linked_at"])
    linked = set()
    for key, history in histories.items():
        if len(history) == 2:
            person = history["moving"][0]
            if person != history["appliance"][0] or person in linked:
                raise ValueError(f"人物対応の不一致 {key}")
            linked.add(person)
    for row in corrections:
        person, at = histories[row["member_id"]]["appliance"]
        if not row["unlinked_at"] or row["unlinked_at"] >= at or owners[row["local_id"]] == person:
            raise ValueError(f"訂正履歴不正 {row['member_id']}")
    names = Counter(person.name for person in population.people.values())
    withdrawn = sum(bool(members[key]["withdrawn_at"]) for key, h in histories.items() if len(h) == 2)
    print(
        "共通の人物ID",
        len(set(owners.values()) & set(people.values())),
        "両側履歴",
        len(linked),
        "退会",
        withdrawn,
        "訂正",
        len(corrections),
        "同姓同名",
        sum(n for n in names.values() if n > 1),
    )
