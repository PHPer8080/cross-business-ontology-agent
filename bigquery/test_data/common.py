from dataclasses import dataclass
from datetime import date, datetime, timedelta
from random import Random
from zoneinfo import ZoneInfo

from faker import Faker

TOKYO = ZoneInfo("Asia/Tokyo")


@dataclass(frozen=True)
class Generation:
    version: str = "v1"
    seed: int = 20260601
    locale: str = "ja_JP"
    ec_history_start: date = date(2025, 6, 1)
    start: date = date(2026, 6, 1)
    end: date = date(2026, 12, 31)
    households: int = 6_000
    contracts: int = 6_200
    accounts: int = 15_000
    history_orders: int = 18_000
    orders: int = 25_000
    shared_people: int = 2_000
    shared_non_head_rate: float = 0.55
    namesake_rate: float = 0.03
    duplicate_account_rate: float = 0.03
    linked_rate: float = 0.40
    correction_rate: float = 0.01
    withdrawal_rate: float = 0.03
    phone_change_rate: float = 0.10
    cancellation_rate: float = 0.08
    corporate_rate: float = 0.25
    postponement_rate: float = 0.10
    repeat_move_rate: float = 0.03
    transfer_rate: float = 0.02
    guest_rate: float = 0.10
    split_shipment_rate: float = 0.05
    return_exchange_rate: float = 0.05
    purchase_first_rate: float = 0.25

    def random(self, purpose: str) -> Random:
        return Random(f"{self.version}:{self.seed}:{purpose}")

    def faker(self, purpose: str) -> Faker:
        provider = Faker(self.locale)
        provider.seed_instance(self.random(purpose).getrandbits(128))
        return provider


@dataclass(frozen=True)
class Person:
    name: str
    birth_year: int
    phone: str
    address: str


@dataclass
class Population:
    moving: dict[str, list[dict]]
    ec: dict[str, list[dict]]
    member_platform: dict[str, list[dict]]
    poc_truth: list[dict]
    people: dict[int, Person]


def midnight(day: date) -> datetime:
    return datetime.combine(day, datetime.min.time(), TOKYO)


def calendar_rows(start: date, end: date):
    for offset in range((end - start).days + 1):
        day = start + timedelta(days=offset)
        yield dict(
            calendar_date=day,
            year=day.year,
            month=day.month,
            month_start_date=day.replace(day=1),
            day_of_week=day.isoweekday(),
        )
