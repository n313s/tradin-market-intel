from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any

from .models import Tick


class Store:
    def __init__(self, database_path: str):
        self.path = Path(database_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        self.pending_ticks: list[tuple] = []
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS ticks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    source TEXT NOT NULL,
                    received_ts REAL NOT NULL,
                    event_ts REAL,
                    bid REAL,
                    ask REAL,
                    last REAL,
                    price REAL,
                    bid_size REAL,
                    ask_size REAL,
                    volume REAL
                );
                CREATE INDEX IF NOT EXISTS idx_ticks_symbol_time ON ticks(symbol, received_ts DESC);
                CREATE TABLE IF NOT EXISTS latest_signals (
                    symbol TEXT PRIMARY KEY,
                    updated_ts REAL NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS source_health (
                    source TEXT PRIMARY KEY,
                    updated_ts REAL NOT NULL,
                    status TEXT NOT NULL,
                    detail TEXT
                );
                CREATE TABLE IF NOT EXISTS signal_history (
                    symbol TEXT NOT NULL,
                    sampled_bucket INTEGER NOT NULL,
                    updated_ts REAL NOT NULL,
                    signal TEXT NOT NULL,
                    directional_score REAL NOT NULL,
                    agreement_index REAL NOT NULL,
                    reference_price REAL,
                    reference_bid REAL,
                    reference_ask REAL,
                    reference_source TEXT,
                    active_sources INTEGER NOT NULL,
                    features_json TEXT,
                    PRIMARY KEY(symbol, sampled_bucket)
                );
                CREATE INDEX IF NOT EXISTS idx_signal_history_symbol_time
                    ON signal_history(symbol, updated_ts);
                """
            )
            # Safe in-place migration for databases created by earlier project versions.
            columns = {row[1] for row in self.conn.execute("PRAGMA table_info(signal_history)").fetchall()}
            if "reference_bid" not in columns:
                self.conn.execute("ALTER TABLE signal_history ADD COLUMN reference_bid REAL")
            if "reference_ask" not in columns:
                self.conn.execute("ALTER TABLE signal_history ADD COLUMN reference_ask REAL")
            if "features_json" not in columns:
                self.conn.execute("ALTER TABLE signal_history ADD COLUMN features_json TEXT")
            self.conn.commit()

    def insert_tick(self, tick: Tick) -> None:
        row = (tick.symbol, tick.source, tick.received_ts, tick.event_ts,
               tick.bid, tick.ask, tick.last, tick.price, tick.bid_size,
               tick.ask_size, tick.volume)
        with self.lock:
            self.pending_ticks.append(row)
            if len(self.pending_ticks) >= 100:
                self._flush_ticks_locked()

    def _flush_ticks_locked(self) -> None:
        if not self.pending_ticks:
            return
        self.conn.executemany(
            """INSERT INTO ticks
            (symbol, source, received_ts, event_ts, bid, ask, last, price, bid_size, ask_size, volume)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            self.pending_ticks,
        )
        self.pending_ticks.clear()
        self.conn.commit()

    def flush(self) -> None:
        with self.lock:
            self._flush_ticks_locked()

    def save_signal(self, symbol: str, updated_ts: float, payload: dict[str, Any]) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO latest_signals(symbol, updated_ts, payload) VALUES(?,?,?) "
                "ON CONFLICT(symbol) DO UPDATE SET updated_ts=excluded.updated_ts, payload=excluded.payload",
                (symbol, updated_ts, json.dumps(payload, ensure_ascii=False)),
            )
            # Compact 5-second signal samples enable forward-return validation without storing
            # the full per-source diagnostics in every historical row.
            if payload.get("reference_price") is not None:
                self.conn.execute(
                    "INSERT OR IGNORE INTO signal_history "
                    "(symbol, sampled_bucket, updated_ts, signal, directional_score, agreement_index, reference_price, reference_bid, reference_ask, reference_source, active_sources, features_json) "
                    "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (symbol, int(updated_ts // 5), updated_ts, payload.get("signal", ""),
                     float(payload.get("directional_score", 0.0)),
                     float(payload.get("agreement_index", 0.0)),
                     float(payload["reference_price"]), payload.get("bid"), payload.get("ask"),
                     payload.get("reference_source"), int(payload.get("active_sources", 0)),
                     json.dumps(payload.get("features", {}), ensure_ascii=False)),
                )
            self.conn.commit()

    def set_source_health(self, source: str, status: str, detail: str = "") -> None:
        import time
        with self.lock:
            self.conn.execute(
                "INSERT INTO source_health(source, updated_ts, status, detail) VALUES(?,?,?,?) "
                "ON CONFLICT(source) DO UPDATE SET updated_ts=excluded.updated_ts, status=excluded.status, detail=excluded.detail",
                (source, time.time(), status, detail[:500]),
            )
            self.conn.commit()

    def latest_signals(self) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT payload FROM latest_signals ORDER BY symbol").fetchall()
        return [json.loads(row["payload"]) for row in rows]

    def latest_ticks(self, limit: int = 100) -> list[dict]:
        with self.lock:
            rows = self.conn.execute(
                "SELECT * FROM ticks ORDER BY received_ts DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def health(self) -> list[dict]:
        with self.lock:
            rows = self.conn.execute("SELECT * FROM source_health ORDER BY source").fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        with self.lock:
            self._flush_ticks_locked()
            self.conn.close()
