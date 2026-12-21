"""Current consumption from MariaDB rows. All timestamps are naive UTC.

>>> from datetime import datetime
>>> now = datetime(2026, 12, 21, 12)
>>> def gas(minutes, value):
...     return {"gas_measured_at_utc": now - timedelta(minutes=minutes), "gas_m3": value}
>>> gas_rate([gas(5, "12.0"), gas(0, "12.1"), gas(0, "12.1")], now)
1.2
>>> gas_rate([gas(10, 12), gas(0, 12)], now)
0.0
>>> gas_rate([gas(11, 12), gas(0, 13)], now) is None
True
>>> gas_rate([gas(5, 12), gas(0, 11)], now) is None
True
>>> def water(minutes, liters):
...     return {"measured_at_utc": now - timedelta(minutes=minutes), "liters": liters}
>>> water_flow([water(4, 9), water(3, 1), water(1, 3), water(0, 8)], now)
1.33
>>> water_flow([water(10, 0)], now)
0.0
>>> water_flow([water(11, 0)], now) is None
True
"""

from datetime import timedelta
from decimal import Decimal


LOOKBACK = timedelta(minutes=10)
WATER_MINUTES = 3


def gas_rate(rows, now):
    """m³/h between two distinct gas timestamps, ignoring repeated P1 readings."""
    start = now - LOOKBACK
    readings = {}
    for row in rows:
        stamp = row["gas_measured_at_utc"]
        if stamp is None or not start <= stamp <= now or row["gas_m3"] is None:
            continue
        value = Decimal(str(row["gas_m3"]))
        if stamp in readings and readings[stamp] != value:
            return None
        readings[stamp] = value
    if len(readings) < 2:
        return None
    previous, latest = sorted(readings)[-2:]
    delta = readings[latest] - readings[previous]
    if delta < 0:
        return None
    seconds = Decimal(str((latest - previous).total_seconds()))
    return round(float(delta * 3600 / seconds), 2)


def water_flow(rows, now):
    """Litres/min over three minutes. A recent heartbeat distinguishes zero from missing."""
    start = now - LOOKBACK
    window = now - timedelta(minutes=WATER_MINUTES)
    observed = False
    liters = Decimal("0")
    for row in rows:
        stamp = row["measured_at_utc"]
        if start <= stamp < now:
            observed = True
            if stamp >= window:
                liters += Decimal(str(row["liters"]))
    return round(float(liters / WATER_MINUTES), 2) if observed else None
