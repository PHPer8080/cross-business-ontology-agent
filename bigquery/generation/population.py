import sys
from dataclasses import replace
from datetime import date, timedelta
from random import Random

from faker import VERSION
from faker.providers.person.ja_JP import Provider as JapaneseNames

from .common import Generation, Person, Population, midnight
from .cross_business import build_platform


def household_ages(family: Random, ages: Random) -> list[tuple[str, int]]:
    # 令和2年国勢調査の一般世帯の家族類型を基準にし、年齢は類型ごとの合成分布から引く。
    kind = family.choices(("single", "couple", "parents", "parent", "other"), (381, 201, 251, 90, 77))[0]
    if kind == "single":
        age = ages.triangular(19, 39, 24) if ages.random() < 0.65 else ages.triangular(30, 85, 49)
        return [("01", int(age))]
    if kind == "other":
        age = ages.randint(21, 65)
        return [("01", age), ("09", age + ages.randint(-2, 12))]
    if kind == "couple":
        age = int(ages.triangular(22, 80, 31))
        return [("01", age), ("02", max(19, age + ages.randint(-5, 5)))]

    count = family.choices((1, 2, 3), (5, 4, 1))[0]
    youngest = int(ages.triangular(0, 25, 3))
    children = [youngest]
    for _ in range(1, count):
        children.append(children[-1] + ages.randint(1, 5))
    age = children[-1] + int(ages.triangular(22, 40, 30))
    group = [("01", age)]
    if kind == "parents":
        group.append(("02", age + ages.randint(-3, 3)))
    return group + [("03", child) for child in reversed(children)]


def create_people(config: Generation):
    names = config.faker("names")
    # ja_JP の標準の姓と名だけでは 2,550 通りしかない。世帯の姓を合成し、同姓ごとに名を重複なく割り当てる。
    first_chars = (
        "青赤浅朝石岩大岡小奥片金上川北木黒坂桜沢島清白杉高竹谷田寺中長西野橋林東平藤古細前松丸三南宮村森山吉若"
    )
    last_chars = "井石浦岡川木口原崎沢島田谷野橋浜林平本松村森山"
    surnames = [a + b for a in first_chars for b in last_chars if a != b]
    surname_rng = config.random("surnames")
    given_names: dict[str, list[str]] = {}
    name_pool = tuple(dict.fromkeys(JapaneseNames.first_names))

    def next_surname(size: int = 1) -> str:
        while surnames:
            surname = surname_rng.choice(surnames)
            if surname not in given_names:
                given_names[surname] = names.random_elements(elements=name_pool, length=len(name_pool), unique=True)
            if len(given_names[surname]) >= size:
                return surname
            surnames.remove(surname)
        raise ValueError("生成規模に対して合成姓の候補が不足しています。")

    locations = config.faker("locations")
    family = config.random("households")
    ages = config.random("ages")
    phones = config.random("phones")
    registrations = config.random("household-registration")

    def location():
        prefecture = locations.prefecture()
        return prefecture, prefecture + locations.town() + locations.chome() + locations.ban() + locations.gou()

    people = {}
    households = []
    residents = []
    adults = []

    def add_person(surname: str, year: int, address: str) -> int:
        person_id = len(people) + 1
        phone = f"TEST-{phones.randrange(10**10):010d}"
        people[person_id] = Person(f"{surname} {given_names[surname].pop()}", year, phone, address)
        return person_id

    for sk in range(1, config.households + 1):
        household_id = f"H{sk:06d}"
        prefecture, address = location()
        group = household_ages(family, ages)
        surname = next_surname(len(group))
        registered = config.start - timedelta(days=registrations.randint(1, 365))
        households.append(
            dict(
                household_sk=sk,
                household_id=household_id,
                registered_date=registered,
                registered_prefecture=prefecture,
                valid_from=midnight(registered),
                valid_to=None,
            )
        )
        for code, age in group:
            person_id = add_person(surname, config.start.year - age, address)
            residents.append((person_id, household_id, code))
            if age >= 19:
                adults.append(person_id)

    # 契約利用者は代表者が多いため、購入者が本人に偏らないよう続柄別に抽選する。
    selection = config.random("shared")
    heads = {person for person, _, code in residents if code == "01"}
    non_heads = round(config.shared_people * config.shared_non_head_rate)
    shared = selection.sample([key for key in adults if key not in heads], non_heads)
    shared.extend(selection.sample([key for key in adults if key in heads], config.shared_people - non_heads))
    selection.shuffle(shared)
    duplicate_count = round(config.accounts * config.duplicate_account_rate)
    if not 0 < len(shared) <= config.accounts - duplicate_count:
        raise ValueError("両事業の共通人数と EC の実人数を確認してください。")
    owners = shared.copy()
    for _ in range(config.accounts - duplicate_count - len(shared)):
        owners.append(add_person(next_surname(), config.start.year - int(ages.triangular(19, 82, 32)), location()[1]))
    # 別事業の無関係な人物を同姓同名にする。共通利用者や世帯内の名前は変更しない。
    pairs = round(len(people) * config.namesake_rate / 2)
    rng = config.random("namesakes")
    shared_set = set(shared)
    sources = rng.sample([key for key in adults if key not in shared_set], pairs)
    targets = rng.sample(owners[len(shared) :], pairs)
    for source, target in zip(sources, targets, strict=True):
        people[target] = replace(people[target], name=people[source].name)
    # 統合元を 1〜3 件ずつ同一人物に割り当て、追加アカウントの総数を保つ。
    duplicates = config.random("duplicates")
    if duplicate_count > len(owners):
        raise ValueError("追加アカウント数が EC の実人数を超えています。")
    remaining = duplicate_count
    for owner in duplicates.sample(owners, duplicate_count):
        count = min(remaining, duplicates.choice((1, 1, 1, 1, 2, 3)))
        owners.extend([owner] * count)
        remaining -= count
        if not remaining:
            break
    return people, households, residents, shared, owners


def generate_population(config: Generation) -> Population:
    if sys.version_info[:2] != (3, 12) or VERSION != "40.4.0":
        raise RuntimeError("生成版 v1 には Python 3.12 と Faker 40.4.0 が必要です。")
    people, households, residents, shared, owners = create_people(config)
    # 代理キーや出力順から人物対応が復元できないよう、事業ごとに独立に並べる。
    config.random("moving-keys").shuffle(residents)
    config.random("ec-keys").shuffle(owners)
    members, affiliations, accounts = [], [], []
    moving_ids = {}
    household_starts = {row["household_id"]: row["valid_from"] for row in households}
    ec_ids: dict[int, list[str]] = {}
    for sk, (person_id, household_id, code) in enumerate(residents, 1):
        member_id = f"M{sk:06d}"
        moving_ids[person_id] = member_id
        person = people[person_id]
        members.append(
            dict(member_sk=sk, household_member_id=member_id, member_name=person.name, birth_year=person.birth_year)
        )
        affiliations.append(
            dict(
                household_id=household_id,
                household_member_id=member_id,
                valid_from=max(household_starts[household_id], midnight(date(person.birth_year, 1, 1))),
                valid_to=None,
                relationship_code=code,
            )
        )

    phones = config.random("phone-change")
    changed = {
        key: f"TEST-{phones.randrange(10**10):010d}"
        for key in phones.sample(shared, round(len(shared) * config.phone_change_rate))
    }
    registration = config.random("registration")
    # E3 は統合前を含む最古の登録日で判定する。履歴開始前の既存会員と開始後の会員を混在させる。
    history_days = (config.start - config.ec_history_start).days
    registration_end = (config.end - config.ec_history_start).days
    for sk, person_id in enumerate(owners, 1):
        customer_id = f"C{sk:06d}"
        ec_ids.setdefault(person_id, []).append(customer_id)
        person = people[person_id]
        registered = midnight(config.ec_history_start) + timedelta(
            days=registration.randrange(-history_days, registration_end)
        )
        accounts.append(
            dict(
                account_sk=sk,
                customer_id=customer_id,
                registered_at=registered,
                account_name=person.name,
                phone=changed.get(person_id, person.phone),
                email=f"{customer_id}@example.invalid",
                address=person.address,
                valid_from=registered,
                valid_to=None,
            )
        )

    truth = [
        dict(person_id=key, household_member_id=moving_ids.get(key), customer_ids=tuple(ec_ids.get(key, ())))
        for key in people
    ]
    first_seen = {row["household_member_id"]: row["valid_from"] for row in affiliations}
    first_seen.update({row["customer_id"]: row["registered_at"] for row in accounts})
    platform = build_platform(config, shared, moving_ids, ec_ids, first_seen)
    return Population(
        moving=dict(dim_household=households, dim_member=members, bridge_household_member=affiliations),
        ec=dict(dim_account=accounts),
        member_platform=platform,
        poc_truth=truth,
        people=people,
    )
