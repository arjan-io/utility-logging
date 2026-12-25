"""Bounded, read-only queries for the utility dashboard.

Raw timestamps are UTC DATETIME values. Calendar labels are Dutch local dates.
Unknown values remain null; an absent period is never presented as zero.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from .costs import active_rules, calculate_lines, electricity_policy
from .flow_rates import gas_rate, water_flow
from . import water_meter


LOCAL = ZoneInfo("Europe/Amsterdam")
UTC = timezone.utc
METRICS = (
    "import_low_kwh", "import_high_kwh", "export_low_kwh", "export_high_kwh",
    "gas_m3", "water_m3", "pv_generated_kwh",
)
COMMODITIES = ("electricity", "gas", "water", "pv")


def number(value):
    return float(value) if value is not None else None


def utc_iso(value):
    return value.replace(tzinfo=UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z") if value else None


def previous_month(month):
    return (month.replace(day=1) - timedelta(days=1)).replace(day=1)


def next_month(month):
    return (month.replace(day=28) + timedelta(days=4)).replace(day=1)


def query(connection, statement, params=()):
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(statement, params)
        return cursor.fetchall()
    finally:
        cursor.close()


def period(row, key):
    result = {"date": row[key].isoformat()}
    result.update({metric: number(row[metric]) for metric in METRICS})
    result["import_total_kwh"] = (result["import_low_kwh"] + result["import_high_kwh"]
                                  if result["import_low_kwh"] is not None and result["import_high_kwh"] is not None else None)
    result["export_total_kwh"] = (result["export_low_kwh"] + result["export_high_kwh"]
                                  if result["export_low_kwh"] is not None and result["export_high_kwh"] is not None else None)
    for commodity in COMMODITIES:
        result[commodity + "_quality"] = row[commodity + "_quality"]
    return result


def empty_period(day):
    return {"date": day.isoformat(), **{metric: None for metric in METRICS},
            "import_total_kwh": None, "export_total_kwh": None,
            **{commodity + "_quality": "unknown" for commodity in COMMODITIES}}


def slots(rows, first, last, key, step):
    by_date = {row[key]: period(row, key) for row in rows}
    result = []
    day = first
    while day <= last:
        result.append(by_date.get(day, empty_period(day)))
        day = step(day)
    return result


def fill_water_months(months, corrections):
    """Use whole-month replacements only while the source month is unavailable.

    >>> day = date(2025, 7, 1)
    >>> month = empty_period(day)
    >>> fixes = [{"usage_month": day, "water_m3": Decimal("16.799")}]
    >>> fill_water_months([month], fixes)
    >>> month["water_m3"], month["water_quality"], month["gas_m3"]
    (16.799, 'estimated', None)
    >>> month.update(water_m3=0, water_quality="complete")
    >>> fill_water_months([month], fixes)
    >>> month["water_m3"]
    0
    """
    values = {row["usage_month"].isoformat(): number(row["water_m3"]) for row in corrections}
    for month in months:
        value = values.get(month["date"])
        if value is not None and (month["water_m3"] is None or
                                  month["water_quality"] in ("unknown", "not_collected")):
            month.update(water_m3=value, water_quality="estimated")


def power_bucket(moment):
    return moment.replace(minute=(moment.minute // 5) * 5, second=0, microsecond=0)


def recent_power(rows, field, start, now):
    buckets = {}
    for row in rows:
        buckets[power_bucket(row["measured_at_utc"])] = row
    result = []
    moment = power_bucket(start)
    while moment <= now:
        row = buckets.get(moment)
        result.append({"time_utc": utc_iso(moment), "value": number(row[field]) if row else None})
        moment += timedelta(minutes=5)
    return result


def recent_water(rows, start, now):
    """An observed zero needs an event; no event means unknown, not zero."""
    buckets = defaultdict(lambda: {"liters": Decimal("0"), "observed": False})
    for row in rows:
        hour = row["measured_at_utc"].replace(minute=0, second=0, microsecond=0)
        buckets[hour]["observed"] = True
        buckets[hour]["liters"] += row["liters"]
    result = []
    hour = start.replace(minute=0, second=0, microsecond=0)
    while hour <= now:
        bucket = buckets.get(hour)
        result.append({"time_utc": utc_iso(hour),
                       "value": float(bucket["liters"]) if bucket and bucket["observed"] else None})
        hour += timedelta(hours=1)
    return result


def annual(months, current_year):
    result = []
    by_month = {row["date"]: row for row in months}
    for year in range(current_year - 4, current_year + 1):
        item = {"year": year, "months": []}
        for month_number in range(1, 13):
            key = date(year, month_number, 1).isoformat()
            item["months"].append(by_month.get(key, empty_period(date(year, month_number, 1))))
        result.append(item)
    return result


def daily_costs(rows, days, daily_rows):
    result = {}
    grouped = defaultdict(lambda: defaultdict(list))
    for row in rows:
        grouped[row["cost_date"].isoformat()][row["commodity"]].append(row)
    for day in days:
        item = {}
        usage = next((row for row in daily_rows if row["usage_date"] == day), None)
        for commodity in ("electricity", "gas", "water"):
            lines = grouped[day.isoformat()].get(commodity, [])
            if not lines or usage is None or usage[commodity + "_quality"] in ("unknown", "not_collected"):
                item[commodity] = None
                continue
            components = defaultdict(Decimal)
            for line in lines:
                components[line["component"]] += line["amount_eur"]
            measured = (sum((usage["import_low_kwh"] or 0, usage["import_high_kwh"] or 0))
                        if commodity == "electricity" else usage["gas_m3"] if commodity == "gas" else usage["water_m3"])
            if measured is None or (measured > 0 and "supply" not in components):
                item[commodity] = None
                continue
            item[commodity] = {
                "components": {key: float(value) for key, value in components.items()},
                "total_eur": float(sum(components.values(), Decimal("0"))),
                "excluding_network_eur": float(sum(
                    (amount for key, amount in components.items() if key != "network"), Decimal("0"))),
                "status": "final" if all(line["status"] == "final" for line in lines) else "estimate",
            }
        result[day.isoformat()] = item
    return result


def meter_today(rows, fields, stamp, start, end, gap_minutes, freshness):
    """Use the first available reading when the midnight interval is missing."""
    samples = {}
    for row in rows:
        at = row[stamp]
        if at is None or at > end or any(row[key] is None for key in fields):
            continue
        reading = tuple(Decimal(str(row[key])) for key in fields)
        if at in samples and samples[at] != reading:
            return None, False
        samples[at] = reading
    before = max((at for at in samples if at <= start), default=None)
    times = sorted(at for at in samples if at >= start)
    if not times:
        return None, False
    approximate = end - times[-1] > timedelta(minutes=freshness)
    if before is None or times[0] - before > timedelta(minutes=gap_minutes):
        before = times[0]
        approximate = True
        if len(times) < 2:
            return None, False
    elif before < start:
        times.insert(0, before)
    for a, b in zip(times, times[1:]):
        if any(new < old for old, new in zip(samples[a], samples[b])):
            return None, False
    baseline = sum(samples[before])
    if before < start:
        after = times[1]
        fraction = Decimal(str((start - before) / (after - before)))
        baseline += (sum(samples[after]) - baseline) * fraction
    return float(sum(samples[times[-1]]) - baseline), approximate


def water_today(rows, start, end):
    events = [row for row in rows if row["measured_at_utc"] >= start]
    if not events:
        return None, False
    times = [start] + [row["measured_at_utc"] for row in events] + [end]
    approximate = any(b - a > timedelta(minutes=15) for a, b in zip(times, times[1:]))
    return float(sum(row["liters"] for row in events)), approximate


def raw_rows(connection, meter_start, raw_end):
    p1 = query(connection, """
        SELECT measured_at_utc, import_w, export_w, gas_m3, gas_measured_at_utc,
               import_low_kwh, import_high_kwh, export_low_kwh, export_high_kwh, meter_tariff_code
        FROM p1_reading WHERE measured_at_utc BETWEEN %s AND %s
        ORDER BY measured_at_utc
    """, (meter_start, raw_end))
    pv = query(connection, """
        SELECT measured_at_utc, current_w, generated_total_kwh
        FROM pv_reading WHERE measured_at_utc BETWEEN %s AND %s
        ORDER BY measured_at_utc
    """, (meter_start, raw_end))
    pv.extend(query(connection, """
        SELECT measured_at_utc, current_w, NULL AS generated_total_kwh
        FROM pv_day_observation
        WHERE current_w IS NOT NULL AND measured_at_utc BETWEEN %s AND %s
        ORDER BY measured_at_utc
    """, (meter_start, raw_end)))
    pv.sort(key=lambda row: row["measured_at_utc"])
    pv_power = [row for row in pv if row["current_w"] is not None]
    water = query(connection, """
        SELECT measured_at_utc, liters FROM water_event
        WHERE measured_at_utc BETWEEN %s AND %s ORDER BY measured_at_utc
    """, (meter_start, raw_end))
    return p1, pv_power, water


def current_values(p1, pv_power, water, raw_end):
    """Include all four P1 registers and the gas meter's own measurement time.

    >>> now = datetime(2026, 12, 22, 14, 30)
    >>> row = dict(measured_at_utc=now, import_w=300, export_w=0, gas_m3=123.456,
    ...            gas_measured_at_utc=now - timedelta(minutes=5),
    ...            import_high_kwh=12, import_low_kwh=34, export_high_kwh=56, export_low_kwh=0)
    >>> current = current_values([row], [], [], now)
    >>> [current[key] for key in METRICS[:4]]
    [34.0, 12.0, 0.0, 56.0]
    >>> current["gas_meter_m3"], current["gas_at_utc"]
    (123.456, '2026-12-22T14:25:00.000Z')
    >>> current_values([dict(row, meter_tariff_code=2)], [], [], now)["meter_tariff_code"]
    2
    >>> current_values([dict(row, meter_tariff_code=1)], [], [], now + timedelta(minutes=3))["meter_tariff_code"] is None
    True
    """
    latest_p1 = p1[-1] if p1 else None
    latest_pv = pv_power[-1] if pv_power else None
    latest_water = water[-1] if water else None
    latest_gas = next((row for row in reversed(p1) if row["gas_m3"] is not None), None)
    p1_fresh = bool(latest_p1 and raw_end - latest_p1["measured_at_utc"] <= timedelta(minutes=2))
    pv_fresh = bool(latest_pv and latest_pv["current_w"] is not None
                    and raw_end - latest_pv["measured_at_utc"] <= timedelta(minutes=10))
    current = {
        "p1_at_utc": utc_iso(latest_p1["measured_at_utc"]) if latest_p1 else None,
        "meter_tariff_code": latest_p1.get("meter_tariff_code") if p1_fresh else None,
        "pv_at_utc": utc_iso(latest_pv["measured_at_utc"]) if latest_pv else None,
        "water_at_utc": utc_iso(latest_water["measured_at_utc"]) if latest_water else None,
        "gas_at_utc": utc_iso(latest_gas["gas_measured_at_utc"] or latest_gas["measured_at_utc"]) if latest_gas else None,
        "import_high_kwh": number(latest_p1["import_high_kwh"]) if latest_p1 else None,
        "import_low_kwh": number(latest_p1["import_low_kwh"]) if latest_p1 else None,
        "export_high_kwh": number(latest_p1["export_high_kwh"]) if latest_p1 else None,
        "export_low_kwh": number(latest_p1["export_low_kwh"]) if latest_p1 else None,
        "import_w": number(latest_p1["import_w"]) if p1_fresh else None,
        "export_w": number(latest_p1["export_w"]) if p1_fresh else None,
        "pv_w": number(latest_pv["current_w"]) if pv_fresh else None,
        "gas_meter_m3": number(latest_gas["gas_m3"]) if latest_gas and raw_end - latest_gas["measured_at_utc"] <= timedelta(hours=2) else None,
        "gas_m3_per_hour": gas_rate(p1, raw_end),
        "water_liters_per_min": water_flow(water, raw_end),
    }
    current["home_w"] = (max(0, current["pv_w"] + current["import_w"] - current["export_w"])
                         if p1_fresh and pv_fresh and current["import_w"] is not None and current["export_w"] is not None else None)
    return current


def live_snapshot(connection, now=None):
    now = (now or datetime.now(UTC)).astimezone(UTC)
    end = now.replace(tzinfo=None)
    rows = raw_rows(connection, end - timedelta(minutes=10), end)
    current = current_values(*rows, end)
    current["water_meter"] = water_meter.public_data(connection)
    return {"current": current, "generated_at_utc": utc_iso(end),
            "today": now.astimezone(LOCAL).date().isoformat()}


def gas_hours(rows, start, end):
    """Split meter increases across UTC hour boundaries, including the partial hour.

    >>> t = datetime(2026, 12, 21, 10)
    >>> def reading(minutes, value):
    ...     return {"gas_measured_at_utc": t + timedelta(minutes=minutes), "gas_m3": value}
    >>> samples = [reading(55, 10), reading(65, 11), reading(65, 11)]
    >>> [r["value"] for r in gas_hours(samples, t, t + timedelta(minutes=66))]
    [0.5, 0.5]
    >>> gas_hours([], t, t)[0]["value"] is None
    True
    """
    samples = {row["gas_measured_at_utc"]: Decimal(str(row["gas_m3"])) for row in rows
               if row["gas_measured_at_utc"] is not None and row["gas_measured_at_utc"] <= end
               and row["gas_m3"] is not None}
    times = sorted(samples)
    totals = defaultdict(float)
    for left, right in zip(times, times[1:]):
        delta = samples[right] - samples[left]
        if delta < 0 or right <= start or right - left > timedelta(minutes=15):
            continue
        cursor = max(left, start)
        while cursor < right:
            hour = cursor.replace(minute=0, second=0, microsecond=0)
            stop = min(right, hour + timedelta(hours=1))
            totals[hour] += float(delta) * ((stop - cursor) / (right - left))
            cursor = stop
    return [{"time_utc": utc_iso(hour), "value": totals.get(hour)}
            for hour in (start + timedelta(hours=i)
                         for i in range(1 + (end - start) // timedelta(hours=1)))]


def today_costs(connection, day, p1, start, end, today):
    usage = {"usage_date": day, "gas_m3": today["gas_m3"],
             "water_m3": today["water_liters"] / 1000 if today["water_liters"] is not None else None}
    for key in METRICS[:4]:
        usage[key] = meter_today(p1, (key,), "measured_at_utc", start, end, 10, 2)[0]
    for commodity, keys in (("electricity", METRICS[:2]), ("gas", ("gas_m3",)), ("water", ("water_m3",))):
        known = all(usage[key] is not None for key in keys)
        usage[commodity + "_quality"] = "estimated" if known else "unknown"
    lines = calculate_lines(day, usage, active_rules(connection, day), electricity_policy(connection, day))
    return daily_costs(lines, [day], [usage])[day.isoformat()]


def snapshot(connection, now=None):
    """Build the dashboard even before the first measurements arrive.

    >>> class EmptyDatabase:
    ...     def cursor(self, dictionary=True): return self
    ...     def execute(self, statement, params): pass
    ...     def fetchall(self): return []
    ...     def close(self): pass
    >>> db = EmptyDatabase()
    >>> now = datetime(2026, 10, 25, 22, 30, tzinfo=UTC)
    >>> data = snapshot(db, now)
    >>> len(data["day_chart"]["gas"]), len(data["day_chart"]["water"])
    (25, 25)
    >>> data["costs"][data["today"]]["electricity"] is None
    True
    >>> live_snapshot(db, now)["current"] == data["current"]
    True
    """
    now = now or datetime.now(UTC)
    local_today = now.astimezone(LOCAL).date()
    yesterday = local_today - timedelta(days=1)
    first_day = yesterday - timedelta(days=30)
    current_month = local_today.replace(day=1)
    first_month = date(local_today.year - 4, 1, 1)
    last_month = previous_month(current_month)
    raw_end = now.astimezone(UTC).replace(tzinfo=None)
    raw_start = raw_end - timedelta(hours=24)
    midnight = datetime.combine(local_today, datetime.min.time(), LOCAL).astimezone(UTC).replace(tzinfo=None)
    # On a 25-hour day the 24-hour graphs no longer include midnight.
    meter_start = min(raw_start, midnight - timedelta(minutes=15))

    daily_rows = query(connection, """
        SELECT * FROM daily_usage WHERE usage_date BETWEEN %s AND %s
        ORDER BY usage_date
    """, (first_day, yesterday))
    month_rows = query(connection, """
        SELECT * FROM monthly_usage WHERE usage_month BETWEEN %s AND %s
        ORDER BY usage_month
    """, (first_month, last_month))
    cost_rows = query(connection, """
        SELECT cost_date, commodity, component, amount_eur, status
        FROM daily_cost_line WHERE cost_date BETWEEN %s AND %s
    """, (yesterday, local_today))
    solar_today = query(connection, """
        SELECT measured_at_utc, generated_kwh FROM pv_day_observation
        WHERE usage_date = %s AND generated_kwh IS NOT NULL
          AND measured_at_utc BETWEEN %s AND %s
        ORDER BY measured_at_utc DESC LIMIT 1
    """, (local_today, midnight, raw_end))
    p1, pv_power, water = raw_rows(connection, meter_start, raw_end)
    readings = {
        "import_total_kwh": meter_today(p1, ("import_low_kwh", "import_high_kwh"),
                                        "measured_at_utc", midnight, raw_end, 10, 2),
        "gas_m3": meter_today(p1, ("gas_m3",), "gas_measured_at_utc", midnight, raw_end, 15, 15),
        "water_liters": water_today(water, midnight, raw_end),
        "pv_generated_kwh": (number(solar_today[0]["generated_kwh"]), False) if solar_today else (None, False),
    }
    today_usage = {
        **{key: value for key, (value, _) in readings.items()},
        "estimated": [key for key, (_, estimated) in readings.items() if estimated],
        "pv_at_utc": utc_iso(solar_today[0]["measured_at_utc"]) if solar_today else None,
    }
    next_day = datetime.combine(local_today + timedelta(days=1), datetime.min.time(), LOCAL)
    day_chart = {
        "start": utc_iso(midnight), "end": utc_iso(next_day.astimezone(UTC)),
        "import_w": recent_power(p1, "import_w", midnight, raw_end),
        "export_w": recent_power(p1, "export_w", midnight, raw_end),
        "pv_w": recent_power(pv_power, "current_w", midnight, raw_end),
        "gas": gas_hours(p1, midnight, raw_end),
        "water": recent_water(water, midnight, raw_end),
    }
    costs = daily_costs(cost_rows, [yesterday], daily_rows)
    try:
        costs[local_today.isoformat()] = today_costs(connection, local_today, p1, midnight, raw_end, today_usage)
    except Exception as exc:
        # Keep readings available if the tariff tables cannot be read.
        print("Dashboard dagkosten:", type(exc).__name__, flush=True)
        costs[local_today.isoformat()] = {}
    p1 = [row for row in p1 if row["measured_at_utc"] >= raw_start]
    water = [row for row in water if row["measured_at_utc"] >= raw_start]
    pv_power = [row for row in pv_power if row["measured_at_utc"] >= raw_start]
    current = current_values(p1, pv_power, water, raw_end)
    current["water_meter"] = water_meter.public_data(connection, history=True)
    water_history = current["water_meter"].pop("history", [])
    months = slots(month_rows, first_month, last_month, "usage_month", next_month)
    try:
        corrections = query(connection, """
            SELECT usage_month, water_m3 FROM water_month_corrections
            WHERE usage_month BETWEEN %s AND %s
        """, (first_month, last_month))
    except Exception as exc:
        # Older installations may not have the optional table or SELECT grant yet.
        if getattr(exc, "errno", None) not in (1142, 1146):
            raise
        print("Watercorrecties niet beschikbaar:", exc.errno, flush=True)
    else:
        fill_water_months(months, corrections)
    return {
        "generated_at_utc": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "timezone": "Europe/Amsterdam", "today": local_today.isoformat(),
        "current": current,
        "water_history": water_history,
        "today_usage": today_usage,
        "days": slots(daily_rows, first_day, yesterday, "usage_date", lambda day: day + timedelta(days=1)),
        "months": months,
        "years": annual(months, local_today.year),
        "costs": costs, "day_chart": day_chart,
        "recent": {
            "import_w": recent_power(p1, "import_w", raw_start, raw_end),
            "export_w": recent_power(p1, "export_w", raw_start, raw_end),
            "pv_w": recent_power(pv_power, "current_w", raw_start, raw_end),
            "water_liters_per_hour": recent_water(water, raw_start, raw_end),
        },
    }
