"""Durable, Pi-local event buffers for P1 readings and water pulses.

The NAS is never touched on the acquisition path. Each SQLite connection
uses WAL and FULL synchronous mode; a committed event may be retried safely.
"""

from datetime import date, datetime, timedelta, timezone
import os
from pathlib import Path
import sqlite3
import threading
from typing import Mapping, Optional
from uuid import uuid4
from zoneinfo import ZoneInfo


P1_COLUMNS = (
    "event_id", "measured_at_utc", "import_low_kwh", "import_high_kwh",
    "export_low_kwh", "export_high_kwh", "gas_m3", "gas_measured_at_utc",
    "import_w", "export_w", "phase_l1_import_w", "phase_l2_import_w",
    "phase_l3_import_w", "phase_l3_export_w", "voltage_l1_v",
    "voltage_l2_v", "voltage_l3_v", "current_l1_a", "current_l2_a",
    "current_l3_a", "meter_tariff_code",
)
WATER_COLUMNS = ("event_id", "measured_at_utc", "event_kind", "liters")
PV_COLUMNS = ("event_id", "measured_at_utc", "generated_total_kwh", "current_w")
PV_DAY_COLUMNS = ("event_id", "measured_at_utc", "usage_date",
                  "generated_kwh", "current_w")
SCHEMAS = {
    "p1": "p1_outbox.sql",
    "water": "water_outbox.sql",
    "pv": "pv_outbox.sql",
    "pv_day": "pv_day_outbox.sql",
}


def utc_timestamp(moment: Optional[datetime] = None) -> str:
    """Return a UTC-naive SQL timestamp, with millisecond precision."""
    moment = moment or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        raise ValueError("Een tijdstip moet een tijdzone bevatten")
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


class Outbox:
    def __init__(self, path: str, kind: str):
        if kind not in SCHEMAS:
            raise ValueError("Onbekende buffer: {}".format(kind))
        self.kind = kind
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.connection = sqlite3.connect(str(self.path), timeout=30, check_same_thread=False)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("PRAGMA synchronous=FULL")
        table = self._table
        found = self.connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not found:
            schema = Path(__file__).resolve().parent / "schema" / SCHEMAS[kind]
            self.connection.executescript(schema.read_text(encoding="utf-8"))
        if kind == "water":
            # Keep the counter identity across restarts and outbox pruning.
            with self.connection:
                self.connection.execute(
                    "CREATE TABLE IF NOT EXISTS water_identity "
                    "(id INTEGER PRIMARY KEY CHECK(id=1), counter_id TEXT NOT NULL)")
                self.connection.execute(
                    "INSERT OR IGNORE INTO water_identity VALUES (1, ?)", (str(uuid4()),))
                self.connection.execute(
                    "CREATE INDEX IF NOT EXISTS ix_water_latest ON water_outbox(measured_at_utc)")

    @property
    def _table(self) -> str:
        return "{}_outbox".format(self.kind)

    def close(self) -> None:
        with self._lock:
            self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def add_p1(self, reading: Mapping[str, object], event_id: Optional[str] = None) -> str:
        if self.kind != "p1":
            raise ValueError("Dit is geen P1-buffer")
        event_id = event_id or str(uuid4())
        values = {column: reading.get(column) for column in P1_COLUMNS}
        values["event_id"] = event_id
        for column in ("measured_at_utc", "import_low_kwh", "import_high_kwh",
                       "export_low_kwh", "export_high_kwh", "import_w", "export_w"):
            if values[column] is None:
                raise ValueError("P1-veld ontbreekt: {}".format(column))
        self._insert_or_verify(P1_COLUMNS, values)
        return event_id

    def add_water(self, kind: str, measured_at_utc: Optional[str] = None,
                  event_id: Optional[str] = None) -> str:
        if self.kind != "water":
            raise ValueError("Dit is geen waterbuffer")
        if kind not in ("pulse", "heartbeat"):
            raise ValueError("Ongeldig waterevent: {}".format(kind))
        values = {
            "event_id": event_id or str(uuid4()),
            "measured_at_utc": measured_at_utc or utc_timestamp(),
            "event_kind": kind,
            "liters": 1 if kind == "pulse" else 0,
        }
        self._insert_or_verify(WATER_COLUMNS, values)
        return values["event_id"]

    def add_pv(self, generated_total_kwh: str, current_w: Optional[int] = None,
               measured_at_utc: Optional[str] = None,
               event_id: Optional[str] = None) -> str:
        if self.kind != "pv":
            raise ValueError("Dit is geen PV-buffer")
        if generated_total_kwh is None:
            raise ValueError("PV-totaalstand ontbreekt")
        values = {
            "event_id": event_id or str(uuid4()),
            "measured_at_utc": measured_at_utc or utc_timestamp(),
            "generated_total_kwh": str(generated_total_kwh),
            "current_w": current_w,
        }
        self._insert_or_verify(PV_COLUMNS, values)
        return values["event_id"]

    def add_pv_day(self, usage_date: str, generated_kwh: Optional[str] = None,
                   current_w: Optional[int] = None,
                   measured_at_utc: Optional[str] = None,
                   event_id: Optional[str] = None) -> str:
        if self.kind != "pv_day":
            raise ValueError("Dit is geen PV-dagbuffer")
        if generated_kwh is None and current_w is None:
            raise ValueError("PV-dagstand en vermogen ontbreken")
        measured_at_utc = measured_at_utc or utc_timestamp()
        if generated_kwh is not None and current_w is None:
            local_tz = ZoneInfo(os.getenv("LOCAL_TIMEZONE", "Europe/Amsterdam"))
            usage_day = date.fromisoformat(str(usage_date))
            observation_day = datetime.fromisoformat(measured_at_utc).replace(
                tzinfo=timezone.utc).astimezone(local_tz).date()
            confirms_closed_day = observation_day > usage_day
            with self._lock:
                previous = self.connection.execute(
                    "SELECT event_id, generated_kwh, measured_at_utc FROM pv_day_outbox "
                    "WHERE usage_date=? AND generated_kwh IS NOT NULL "
                    "AND current_w IS NULL ORDER BY measured_at_utc DESC LIMIT 1",
                    (str(usage_date),),
                ).fetchone()
                if previous is not None and previous["generated_kwh"] == str(generated_kwh):
                    previous_day = datetime.fromisoformat(previous["measured_at_utc"]).replace(
                        tzinfo=timezone.utc).astimezone(local_tz).date()
                    if (previous_day > usage_day) == confirms_closed_day:
                        return previous["event_id"]
        values = {
            "event_id": event_id or str(uuid4()),
            "measured_at_utc": measured_at_utc,
            "usage_date": str(usage_date),
            "generated_kwh": str(generated_kwh) if generated_kwh is not None else None,
            "current_w": current_w,
        }
        self._insert_or_verify(PV_DAY_COLUMNS, values)
        return values["event_id"]

    def _insert_or_verify(self, columns, values) -> None:
        table = self._table
        names = ", ".join(columns)
        placeholders = ", ".join("?" for _ in columns)
        with self._lock:
            try:
                with self.connection:
                    self.connection.execute(
                        "INSERT INTO {} ({}) VALUES ({})".format(table, names, placeholders),
                        tuple(values[column] for column in columns),
                    )
            except sqlite3.IntegrityError:
                existing = self.connection.execute(
                    "SELECT {} FROM {} WHERE event_id=?".format(names, table),
                    (values["event_id"],),
                ).fetchone()
                if existing is None or any(
                    existing[column] != values[column] for column in columns
                ):
                    raise

    def pending(self, limit: int = 100):
        if limit < 1:
            raise ValueError("limit moet positief zijn")
        with self._lock:
            return [dict(row) for row in self.connection.execute(
                "SELECT * FROM {} WHERE delivered_at_utc IS NULL "
                "ORDER BY measured_at_utc, event_id LIMIT ?".format(self._table),
                (limit,),
            )]

    def mark_delivered(self, event_id: str) -> None:
        with self._lock:
            with self.connection:
                self.connection.execute(
                    "UPDATE {} SET delivered_at_utc=? "
                    "WHERE event_id=? AND delivered_at_utc IS NULL".format(self._table),
                    (utc_timestamp(), event_id),
                )

    def pending_count(self) -> int:
        with self._lock:
            return self.connection.execute(
                "SELECT COUNT(*) FROM {} WHERE delivered_at_utc IS NULL".format(self._table)
            ).fetchone()[0]

    def prune_delivered(self, retention_days: int = 7, limit: int = 1000,
                        now: Optional[datetime] = None) -> int:
        """Remove old acknowledgements in small batches; pending events survive."""
        if retention_days < 1 or limit < 1:
            raise ValueError("Bewaartermijn en batchgrootte moeten positief zijn")
        now = now or datetime.now(timezone.utc)
        cutoff = utc_timestamp(now - timedelta(days=retention_days))
        with self._lock:
            with self.connection:
                cursor = self.connection.execute(
                    "DELETE FROM {0} WHERE event_id IN ("
                    "SELECT event_id FROM {0} WHERE delivered_at_utc IS NOT NULL "
                    "AND delivered_at_utc < ? ORDER BY delivered_at_utc LIMIT ?)".format(
                        self._table),
                    (cutoff, limit),
                )
                return cursor.rowcount

    def water_pulses_total(self) -> int:
        if self.kind != "water":
            raise ValueError("Dit is geen waterbuffer")
        with self._lock:
            return self.connection.execute(
                "SELECT pulses_total FROM water_counter WHERE id=1"
            ).fetchone()[0]
