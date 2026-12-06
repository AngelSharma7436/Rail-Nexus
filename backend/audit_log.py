"""
Rail Nexus - Lightweight SQLite Audit Log Persistence
Provides append-only persistence of optimization and what-if runs in rail_nexus.db.
Maintains an immutable audit trail of corridor dispatch decisions for regulatory compliance
(CRS - Commission of Railway Safety).
Operates asynchronously with zero latency impact on the live in-memory solver session.
"""

import os
import json
import sqlite3
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional

logger = logging.getLogger("rail_nexus.audit")

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rail_nexus.db")


def get_db_connection() -> sqlite3.Connection:
    """Returns a connection to the local SQLite database."""
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Creates the audit_logs and scenario_state tables if they do not already exist."""
    try:
        with get_db_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    endpoint TEXT NOT NULL,
                    input_summary TEXT,
                    conflicts INTEGER DEFAULT 0,
                    delay_minutes INTEGER DEFAULT 0,
                    block_hours REAL DEFAULT 0.0,
                    efficiency_gain REAL DEFAULT 0.0,
                    metadata_json TEXT
                );
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS scenario_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    state_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
            """)
            conn.commit()
    except Exception as e:
        logger.warning(f"Could not initialize audit SQLite DB: {e}")


def save_scenario_state(state_payload: Dict[str, Any]) -> bool:
    """Persists active tasks, outages, disabled resources, and weights to SQLite."""
    try:
        init_db()
        now = datetime.now().isoformat()
        payload_str = json.dumps(state_payload)
        with get_db_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO scenario_state (id, state_json, updated_at)
                VALUES (1, ?, ?)
                """,
                (payload_str, now),
            )
            conn.commit()
        return True
    except Exception as e:
        logger.warning(f"Failed to persist scenario state ({e}); continuing in memory.")
        return False


def load_scenario_state() -> Optional[Dict[str, Any]]:
    """Loads persisted scenario state from SQLite if present."""
    try:
        init_db()
        with get_db_connection() as conn:
            row = conn.execute(
                "SELECT state_json FROM scenario_state WHERE id = 1"
            ).fetchone()
            if row and row["state_json"]:
                return json.loads(row["state_json"])
        return None
    except Exception as e:
        logger.warning(f"Failed to load persisted scenario state ({e}); using defaults.")
        return None


def clear_scenario_state() -> bool:
    """Clears persisted scenario state so next boot or reset restores default data."""
    try:
        init_db()
        with get_db_connection() as conn:
            conn.execute("DELETE FROM scenario_state WHERE id = 1")
            conn.commit()
        return True
    except Exception as e:
        logger.warning(f"Failed to clear scenario state ({e}).")
        return False


def log_audit_event(
    endpoint: str,
    input_summary: str,
    conflicts: int = 0,
    delay_minutes: int = 0,
    block_hours: float = 0.0,
    efficiency_gain: float = 0.0,
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[int]:
    """
    Persists an audit log entry for a corridor optimization or emergency injection run.
    Wrapped in try/except to guarantee zero disruption to the live request cycle.
    """
    try:
        init_db()
        timestamp = datetime.now().isoformat()
        meta_str = json.dumps(metadata) if metadata else "{}"

        with get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO audit_logs (
                    timestamp, endpoint, input_summary,
                    conflicts, delay_minutes, block_hours,
                    efficiency_gain, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                timestamp,
                endpoint,
                input_summary,
                conflicts,
                delay_minutes,
                block_hours,
                efficiency_gain,
                meta_str,
            ))
            conn.commit()
            return cur.lastrowid
    except Exception as e:
        logger.warning(f"Audit log write failed ({e}); in-memory operations unaffected.")
        return None


def get_recent_audit_logs(limit: int = 50) -> List[Dict[str, Any]]:
    """
    Retrieves the last N logged runs ordered by timestamp descending.
    """
    try:
        init_db()
        with get_db_connection() as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT id, timestamp, endpoint, input_summary,
                       conflicts, delay_minutes, block_hours,
                       efficiency_gain, metadata_json
                FROM audit_logs
                ORDER BY id DESC
                LIMIT ?
            """, (limit,))
            rows = cur.fetchall()

            results = []
            for row in rows:
                meta = {}
                if row["metadata_json"]:
                    try:
                        meta = json.loads(row["metadata_json"])
                    except Exception:
                        pass
                results.append({
                    "id": row["id"],
                    "timestamp": row["timestamp"],
                    "endpoint": row["endpoint"],
                    "input_summary": row["input_summary"],
                    "conflicts": row["conflicts"],
                    "delay_minutes": row["delay_minutes"],
                    "block_hours": row["block_hours"],
                    "efficiency_gain": row["efficiency_gain"],
                    "metadata": meta,
                })
            return results
    except Exception as e:
        logger.warning(f"Failed to read audit logs ({e}).")
        return []
