from bisect import bisect_right
from calendar import monthrange
from datetime import UTC, date, timedelta
from itertools import pairwise
from random import Random

from .common import TOKYO, Generation, Population, calendar_rows, midnight
from .cross_business import resolve_link_accounts, shared_purchases

# カテゴリ、税抜の基準価格、通常期の購入頻度の重み。
PRODUCT_GROUPS = (
    ("冷蔵庫", 96000, 10),
    ("洗濯機", 76000, 10),
    ("エアコン", 88000, 8),
    ("電子レンジ", 23000, 14),
    ("炊飯器", 18000, 13),
    ("掃除機", 25000, 15),
    ("空気清浄機", 21000, 10),
    ("電気ケトル", 5200, 12),
    ("暖房器具", 12000, 8),
)


def ec_catalog(config: Generation):
    products = []
    brands = ("青葉電機", "東雲家電", "白波電器", "港テクニカ")
    for category, _, _ in PRODUCT_GROUPS:
        for model in range(12):
            sk = len(products) + 1
            brand = brands[model % len(brands)]
            products.append(
                dict(
                    product_sk=sk,
                    product_id=f"P{sk:04}",
                    product_name=f"{brand} {category} {sk:04}",
                    category=category,
                    brand=brand,
                    valid_from=midnight(config.ec_history_start),
                    valid_to=None,
                )
            )
    coupons = []
    for year in (config.ec_history_start.year, config.start.year):
        for label, month, last in (("夏の家電フェア", 6, 8), ("秋の暮らし応援", 9, 10), ("年末セール", 11, 12)):
            coupons.append(
                dict(
                    coupon_sk=len(coupons) + 1,
                    coupon_code=f"CP{year}{month:02}",
                    campaign_name=f"{year}年{label}",
                    start_date=date(year, month, 1),
                    end_date=date(year, last, monthrange(year, last)[1]),
                )
            )
    return products, coupons


def account_history(population: Population):
    accounts = {a["customer_id"]: a for a in population.ec["dim_account"]}
    histories = {}
    merges = []
    for row in population.poc_truth:
        if not row["customer_ids"]:
            continue
        history = sorted(
            (accounts[key] for key in row["customer_ids"]), key=lambda a: (a["registered_at"], a["account_sk"])
        )
        histories[row["person_id"]] = history
        for step, (source, target) in enumerate(pairwise(history), 1):
            merged = max(source["registered_at"], target["registered_at"]) + timedelta(hours=step)
            merges.append(
                dict(merged_from_id=source["customer_id"], merged_to_id=target["customer_id"], merged_at=merged)
            )
    return histories, merges


def ec_schedule(config: Generation, population: Population, histories: dict):
    rng = config.random("ec-orders")
    shared = shared_purchases(config, population, histories)
    # 成約翌日以降に購入枠がない人も、期間内の無作為抽選で先行購入に変えない。
    shared_keys = {row["person_id"] for row in population.poc_truth if row["household_member_id"]}
    events = []
    for first, last, total in (
        (config.ec_history_start, config.start - timedelta(days=1), config.history_orders),
        (config.start, config.end - timedelta(days=1), config.orders),
    ):
        current = first == config.start
        pool = sorted(
            (rows[0]["registered_at"].date(), key)
            for key, rows in histories.items()
            if not current or key not in shared_keys
        )
        registered = [day for day, _ in pool]
        reserved = shared if current else []
        completed = total - round(total * 0.04)
        guests = round(completed * config.guest_rate)
        days = [first + timedelta(days=n) for n in range((last - first).days + 1)]
        weights = [(1.25 if d.weekday() >= 5 else 1) * (1.2 if d.month in (3, 7, 12) else 1) for d in days]
        slots = [(day, key, False) for day, key in reserved]
        if len(slots) + guests > completed:
            raise ValueError("期間内の完了注文が共通人物とゲストの必要数に足りません")
        for index, day in enumerate(rng.choices(days, weights, k=total - len(reserved))):
            cancelled = index >= completed - len(reserved)
            guest = index < guests or (cancelled and rng.random() < config.guest_rate)
            key = None if guest else pool[rng.randrange(bisect_right(registered, day))][1]
            slots.append((day, key, cancelled))
        for day, key, cancelled in slots:
            hour = int(rng.triangular(0, 24, 20))
            at = (midnight(day) + timedelta(hours=hour, seconds=rng.randrange(3600))).astimezone(UTC)
            account = None
            if key is not None:
                account = next(r["account_sk"] for r in reversed(histories[key]) if r["registered_at"] <= at)
            events.append((at, account, cancelled))
    return sorted(events, key=lambda e: e[0])


def allocate_discount(shipments: list[dict], discount: int):
    amounts = [line["shipped_qty"] * line["unit_price_excl_tax"] for line in shipments]
    total = sum(amounts)
    if not 0 <= discount <= total:
        raise ValueError("値引きが出荷金額の範囲外です")
    if not discount:
        return
    remainders = []
    for row, amount in zip(shipments, amounts, strict=True):
        row["allocated_discount_excl_tax"], fraction = divmod(amount * discount, total)
        remainders.append((-fraction, row["shipment_line_id"], row))
    extra = discount - sum(row["allocated_discount_excl_tax"] for row in shipments)
    for _, _, row in sorted(remainders)[:extra]:
        row["allocated_discount_excl_tax"] += 1


def basket(rng: Random, day: date, split: bool):
    weights = [weight for _, _, weight in PRODUCT_GROUPS]
    weights[2] = 22 if day.month in (6, 7, 8) else 4
    weights[8] = 20 if day.month in (11, 12, 1, 2) else 2
    main = rng.choices(range(len(weights)), weights)[0]
    same_line = split and main >= 3 and rng.random() < 0.35
    groups = [main]
    if (split and not same_line) or rng.random() < 0.19:
        weights[main] = 0
        groups.append(rng.choices(range(len(weights)), weights)[0])
    items = []
    for i, group in enumerate(groups):
        # 季節家電は閑散期に定番機種へ絞り、通年商品は一部のモデルを月替わりにする。
        if group == 8:
            model = rng.randrange(12 if day.month in (11, 12, 1, 2) else 4)
        elif group == 2:
            model = rng.randrange(12 if day.month in (6, 7, 8) else 4)
        else:
            model = rng.choice((*range(8), 8 + day.month % 4))
        product = group * 12 + model + 1
        qty = 2 if (i == 0 and same_line) or (group >= 3 and rng.random() < 0.08) else 1
        price = round(PRODUCT_GROUPS[group][1] * (0.58 + 0.14 * (model % 8)) * rng.uniform(0.92, 1.06) / 100) * 100
        items.append((product, None, qty, price))
    if main < 3:
        if rng.random() < (0.95 if main == 2 else 0.62):
            items.append((None, "INSTALL", 1, 14000 if main == 2 else 4000))
        if rng.random() < 0.22:
            items.append((None, "RECYCLE", 1, 3500))
    return items, same_line


def ec_order(config: Generation, ec: dict, order_id: str, event: tuple, split: bool, sales: Random, shipping: Random):
    at, account, cancelled = event
    day = at.astimezone(TOKYO).date()
    items, same_line = basket(sales, day, split)
    gross = sum(qty * price for _, _, qty, price in items)
    coupon = next((c["coupon_sk"] for c in ec["dim_coupon"] if c["start_date"] <= day <= c["end_date"]), None)
    if sales.random() >= 0.26:
        coupon = None
    coupon_value = min(gross // 5, sales.choice((500, 1000, 2000))) if coupon else 0
    points = sales.randint(1, min(3000, gross - coupon_value)) if account and sales.random() < 0.32 else 0
    ec["fact_order"].append(
        dict(
            order_id=order_id,
            order_date=day,
            account_sk=account,
            coupon_sk=coupon,
            ordered_at=at,
            order_status="cancelled" if cancelled else "completed",
            guest_email=None if account else f"guest-{order_id}@example.invalid",
            shipping_fee_excl_tax=0 if gross >= 10000 else 600,
            coupon_discount_excl_tax=coupon_value,
            point_discount_excl_tax=points,
        )
    )
    shipments = []
    remaining = (config.end - day).days
    first = min(shipping.randint(1, 4), remaining - int(split))
    later = min(first + shipping.randint(1, 4), remaining)
    for line, (product, service, qty, price) in enumerate(items, 1):
        kind = "product" if product else "service"
        ec["fact_order_line"].append(
            dict(
                order_id=order_id,
                line_no=line,
                order_date=day,
                account_sk=account,
                product_sk=product,
                item_type=kind,
                service_code=service,
                ordered_qty=qty,
                unit_price_excl_tax=price,
            )
        )
        if cancelled:
            continue
        parts = [(int(split and line == 2 and product is not None), qty)]
        if line == 1 and same_line:
            parts = [(0, 1), (1, qty - 1)]
        for parcel, units in parts:
            shipped = midnight(day + timedelta(days=later if parcel else first)) + timedelta(hours=10 + parcel)
            shipments.append(
                dict(
                    shipment_line_id=f"{order_id}-L{line}-{parcel}",
                    shipment_id=f"{order_id}-S{parcel}",
                    order_id=order_id,
                    line_no=line,
                    shipment_date=shipped.date(),
                    account_sk=account,
                    product_sk=product,
                    shipped_at=shipped.astimezone(UTC),
                    item_type=kind,
                    service_code=service,
                    shipped_qty=units,
                    unit_price_excl_tax=price,
                    allocated_discount_excl_tax=0,
                )
            )
    if shipments:
        allocate_discount(shipments, coupon_value + points)
        ec["fact_shipment_line"].extend(shipments)
    return [row for row in shipments if row["product_sk"] is not None]


def ec_returns(config: Generation, ec: dict, candidates: list[list[dict]], count: int, rng: Random):
    # 出荷後の観測日数が短い注文は、年末までに返品される確率を低くする。
    ranked = []
    for rows in candidates:
        eligible = [r for r in rows if r["shipment_date"] < config.end]
        if not eligible:
            continue
        exposure = min(1, (config.end - eligible[0]["shipment_date"]).days / 14)
        category = ec["dim_product"][eligible[0]["product_sk"] - 1]["category"]
        weight = {"電気ケトル": 0.16, "空気清浄機": 0.65, "エアコン": 1.25, "洗濯機": 1.20}.get(category, 1.0)
        ranked.append((rng.expovariate(exposure * weight), eligible))
    if len(ranked) < count:
        raise ValueError("期間末までに返品可能な注文が不足しています")
    for _, rows in sorted(ranked, key=lambda pair: pair[0])[:count]:
        selected = rows if rng.random() < 0.18 else [rng.choice(rows)]
        order_id = rows[0]["order_id"]
        last = max(row["shipment_date"] for row in selected)
        day = last + timedelta(days=rng.randint(1, min(21, (config.end - last).days)))
        for row in selected:
            exchange = rng.random() < 0.27
            units = rng.randint(1, row["shipped_qty"])
            net = row["shipped_qty"] * row["unit_price_excl_tax"] - row["allocated_discount_excl_tax"]
            ec["fact_return"].append(
                dict(
                    return_line_id=f"R-{row['shipment_line_id']}",
                    return_id=f"R-{order_id}",
                    shipment_line_id=row["shipment_line_id"],
                    order_id=order_id,
                    return_date=day,
                    account_sk=row["account_sk"],
                    product_sk=row["product_sk"],
                    returned_at=(midnight(day) + timedelta(hours=14)).astimezone(UTC),
                    return_type="exchange" if exchange else "refund",
                    returned_qty=units,
                    refund_excl_tax=0 if exchange else net * units // row["shipped_qty"],
                )
            )


def generate_ec(config: Generation, population: Population):
    products, coupons = ec_catalog(config)
    histories, merges = account_history(population)
    resolve_link_accounts(population.member_platform["member_links"], merges)
    events = ec_schedule(config, population, histories)
    ec = dict(
        dim_date=list(calendar_rows(config.ec_history_start, config.end)),
        dim_account=population.ec["dim_account"],
        dim_product=products,
        dim_coupon=coupons,
        bridge_account_merge=merges,
        fact_order=[],
        fact_order_line=[],
        fact_shipment_line=[],
        fact_return=[],
    )
    sales = config.random("ec-sales")
    shipping = config.random("ec-shipments")
    returns = config.random("ec-returns")
    for first, total in ((0, config.history_orders), (config.history_orders, config.orders)):
        group = events[first : first + total]
        completed = [i for i, (_, _, cancelled) in enumerate(group) if not cancelled]
        split_pool = [i for i in completed if (config.end - group[i][0].astimezone(TOKYO).date()).days >= 2]
        splits = set(shipping.sample(split_pool, round(len(completed) * config.split_shipment_rate)))
        candidates = []
        for i, event in enumerate(group):
            rows = ec_order(config, ec, f"O{first + i + 1:07}", event, i in splits, sales, shipping)
            if rows:
                candidates.append(rows)
        ec_returns(config, ec, candidates, round(len(completed) * config.return_exchange_rate), returns)
    population.ec = ec
