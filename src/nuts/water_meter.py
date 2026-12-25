"""Physical water readings anchored to the Pi's persistent litre counter."""
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .tariff_logic import InputError

LOCAL = ZoneInfo("Europe/Amsterdam")


def liters(value):
    match = re.fullmatch(r"([0-9]{1,9})(?:,([0-9]{1,3}))?", value.strip())
    if not match:
        raise InputError("Vul m³ in zonder duizendtallenpunt, bijvoorbeeld 1284,637.")
    return int(match[1]) * 1000 + int((match[2] or "").ljust(3, "0"))


def counter():
    path = Path(os.environ["WATER_OUTBOX_PATH"]).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
        row = db.execute("""
            SELECT counter_id, pulses_total, (SELECT MAX(measured_at_utc) FROM water_outbox)
            FROM water_identity JOIN water_counter USING (id) WHERE id=1
        """).fetchone()
    if not row or not row[2]:
        return None
    age = datetime.now(timezone.utc).replace(tzinfo=None) - datetime.fromisoformat(row[2])
    return row[:2] if timedelta(seconds=-5) <= age <= timedelta(minutes=10) else None


def read_counter():
    try:
        return counter()
    except (sqlite3.Error, KeyError, OSError, ValueError):
        return None


def records(connection, lock=False, admin=False, current_only=False):
    columns = ("id, measured_at_utc, reading_date, counter_id, pulses_total, actual_liters, "
               "expected_liters, withdrawn_at_utc")
    if admin:
        columns += ", note"
    sql = "SELECT " + columns + " FROM water_meter_readings"
    if current_only:
        sql += (" WHERE withdrawn_at_utc IS NULL AND counter_id IS NOT NULL"
                " AND pulses_total IS NOT NULL ORDER BY measured_at_utc DESC, id DESC LIMIT 1")
    else:
        sql += " ORDER BY COALESCE(measured_at_utc, reading_date) DESC, id DESC"
    if lock:
        sql += " FOR UPDATE"
    with closing(connection.cursor(dictionary=True)) as cursor:
        cursor.execute(sql, ())
        return cursor.fetchall()


def latest(rows):
    """Date-only readings are history, never a reference for the pulse counter.

    >>> old = dict(withdrawn_at_utc=None, counter_id=None, pulses_total=None)
    >>> active = dict(withdrawn_at_utc=None, counter_id="a", pulses_total=0)
    >>> latest([old, dict(active, withdrawn_at_utc=True), active]) is active
    True
    >>> latest([old]) is None
    True
    """
    return next((row for row in rows if row["withdrawn_at_utc"] is None
                 and row["counter_id"] is not None and row["pulses_total"] is not None), None)


def estimate(anchor, sample):
    """Keep the original pulse count independent of all manual corrections.

    >>> base = dict(counter_id="a", pulses_total=30, actual_liters=1284637)
    >>> estimate(base, ("a", 75))
    1284682
    >>> estimate(base, ("b", 75)) is None and estimate(base, ("a", 0)) is None
    True
    >>> liters("1284,637"), liters("1,2"), liters("0")
    (1284637, 1200, 0)
    >>> difference(dict(actual_liters=1000, expected_liters=1045))
    '-45 L'
    """
    if not anchor or not sample or sample[0] != anchor["counter_id"] or sample[1] < anchor["pulses_total"]:
        return None
    return anchor["actual_liters"] + sample[1] - anchor["pulses_total"]


def difference(row):
    if row["expected_liters"] is None:
        return "—"
    delta = row["actual_liters"] - row["expected_liters"]
    return "{:+d} L".format(delta) if delta else "Geen verschil"


def dashboard_history(rows):
    """Compare successive valid readings using Amsterdam calendar days.

    >>> from datetime import date
    >>> older = dict(measured_at_utc=None, reading_date=date(2026, 12, 17),
    ...              actual_liters=1116000, withdrawn_at_utc=None)
    >>> newer = dict(older, measured_at_utc=datetime(2026, 12, 22, 23, 30),
    ...              reading_date=None, actual_liters=1118856)
    >>> history = dashboard_history([newer, dict(older, withdrawn_at_utc=True), older])
    >>> history[0]
    {'date': '23-12-2026', 'actual': 1118856, 'usage_liters': 2856, 'days': 6}
    >>> history[1]["usage_liters"] is None
    True
    """
    result = []
    previous_day = previous_liters = None
    for row in reversed(rows):
        if row["withdrawn_at_utc"] is not None:
            continue
        stamp = row["measured_at_utc"]
        day = (stamp.replace(tzinfo=timezone.utc).astimezone(LOCAL).date()
               if stamp is not None else row["reading_date"])
        liters_now = row["actual_liters"]
        days = usage = None
        if previous_day is not None and liters_now >= previous_liters:
            days = (day - previous_day).days
            usage = liters_now - previous_liters
        result.append({"date": day.strftime("%d-%m-%Y"), "actual": liters_now,
                       "usage_liters": usage, "days": days})
        previous_day, previous_liters = day, liters_now
    return result[-12:][::-1]


def public_data(connection, history=False):
    try:
        rows = records(connection, current_only=not history)
        anchor = latest(rows)
        sample = read_counter()
        value = estimate(anchor, sample)
        status = ("Meterstand nodig" if not anchor else "Geen recente pulsteller" if not sample
                  else "Nieuwe aflezing nodig" if value is None else
                  "Gecontroleerd op " + local_date(anchor))
        result = {"liters": value, "status": status}
        if history:
            result["history"] = dashboard_history(rows)
        return result
    except Exception as exc:
        # Keep the rest of the dashboard available during rollout.
        print("Watermeter:", type(exc).__name__, flush=True)
        return {"liters": None, "status": "Meterstand niet beschikbaar"}


def local_date(row):
    if row["measured_at_utc"] is None:
        return row["reading_date"].strftime("%d-%m-%Y")
    return row["measured_at_utc"].replace(tzinfo=timezone.utc).astimezone(LOCAL).strftime("%d-%m-%Y %H:%M")


def version(rows):
    anchor = latest(rows)
    return "{}-{}".format(rows[0]["id"] if rows else 0, anchor["id"] if anchor else 0)


def prepare(rows, form):
    if form.get("version") != version(rows):
        raise InputError("De historie is gewijzigd. Controleer de meter opnieuw.")
    sample = read_counter()
    if not sample:
        raise InputError("Geen recente meting. Controleer de waterlezer.")
    actual = liters(form.get("reading", ""))
    note = form.get("note", "").strip()
    if len(note) > 255:
        raise InputError("Gebruik maximaal 255 tekens voor de toelichting.")
    anchor = latest(rows)
    expected = estimate(anchor, sample)
    if expected is not None and actual < anchor["actual_liters"]:
        raise InputError("De stand is lager dan de vorige fysieke aflezing. Controleer die eerst.")
    return dict(counter_id=sample[0], pulses_total=sample[1], actual_liters=actual,
                expected_liters=expected, note=note)


def apply(connection, form, withdraw=False):
    rows = records(connection, lock=True)
    if form.get("version") != version(rows):
        raise InputError("De historie is gewijzigd. Controleer de meter opnieuw.")
    with closing(connection.cursor()) as cursor:
        if withdraw:
            anchor = latest(rows)
            if not anchor or form.get("confirm") != "yes" or form.get("id") != str(anchor["id"]):
                raise InputError("Bevestig het intrekken van de laatste geldige stand.")
            cursor.execute("UPDATE water_meter_readings SET withdrawn_at_utc=UTC_TIMESTAMP(3) "
                           "WHERE id=%s AND withdrawn_at_utc IS NULL", (anchor["id"],))
            return "Stand ingetrokken. De vorige geldige stand geldt weer, indien beschikbaar."
        row = prepare(rows, form)
        if form.get("sample") != "{}:{}".format(row["counter_id"], row["pulses_total"]):
            raise InputError("De pulsteller is veranderd. Lees de meter opnieuw af als er geen water loopt.")
        cursor.execute("""
            INSERT INTO water_meter_readings
            (measured_at_utc, counter_id, pulses_total, actual_liters, expected_liters, note)
            VALUES (UTC_TIMESTAMP(3), %(counter_id)s, %(pulses_total)s, %(actual_liters)s,
                    %(expected_liters)s, %(note)s)
        """, row)
    return "Meterstand opgeslagen."
