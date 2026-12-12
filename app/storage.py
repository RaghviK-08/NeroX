"""Dual-SQLite WAL + Perimeter Vault + FRAM Capsule persistence engine for GridPulse."""

from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .raid import (
    compute_event_hash,
    encode_parity_shard,
    pack_event_record,
    recover_from_parity,
    unpack_event_record,
    verify_hash_chain,
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M:%S")


class GridStorage:
    """Manages Edge Flash SQLite WAL, Dry-Zone Perimeter Vault, and Cloud SCADA SQLite."""

    def __init__(self, data_dir: Path | str | None = None) -> None:
        base = Path(data_dir) if data_dir else Path(__file__).resolve().parent.parent / "data"
        base.mkdir(parents=True, exist_ok=True)
        self.data_dir = base
        self.edge_db_path = base / "edge_store.db"
        self.vault_db_path = base / "perimeter_vault.db"
        self.cloud_db_path = base / "cloud_store.db"
        self._lock = threading.RLock()
        self._init_dbs()

    @contextlib.contextmanager
    def _connect(self, path: Path) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = FULL;")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_dbs(self) -> None:
        with self._lock:
            with self._connect(self.edge_db_path) as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS edge_ledger (
                        seq_id        INTEGER PRIMARY KEY AUTOINCREMENT,
                        substation_id TEXT NOT NULL,
                        node_id       TEXT NOT NULL,
                        created_at    TEXT NOT NULL,
                        tick          INTEGER NOT NULL,
                        event_type    TEXT NOT NULL,
                        payload_json  TEXT NOT NULL,
                        prev_hash     TEXT NOT NULL,
                        curr_hash     TEXT NOT NULL,
                        sync_state    TEXT NOT NULL DEFAULT 'PENDING',
                        flash_intact  INTEGER NOT NULL DEFAULT 1,
                        acked_at      TEXT
                    );

                    CREATE TABLE IF NOT EXISTS fram_capsules (
                        id            INTEGER PRIMARY KEY AUTOINCREMENT,
                        seq_id        INTEGER NOT NULL UNIQUE,
                        substation_id TEXT NOT NULL,
                        node_id       TEXT NOT NULL,
                        created_at    TEXT NOT NULL,
                        tick          INTEGER NOT NULL,
                        event_type    TEXT NOT NULL,
                        payload_json  TEXT NOT NULL,
                        prev_hash     TEXT NOT NULL,
                        curr_hash     TEXT NOT NULL,
                        crushed       INTEGER NOT NULL DEFAULT 0,
                        harvested     INTEGER NOT NULL DEFAULT 0
                    );
                    """
                )

            with self._connect(self.vault_db_path) as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS parity_shards (
                        shard_id      INTEGER PRIMARY KEY AUTOINCREMENT,
                        vault_id      TEXT NOT NULL,
                        tick          INTEGER NOT NULL,
                        seq_a         INTEGER NOT NULL,
                        node_a        TEXT NOT NULL,
                        seq_b         INTEGER NOT NULL,
                        node_b        TEXT NOT NULL,
                        parity_blob   BLOB NOT NULL,
                        block_a_blob  BLOB,
                        block_b_blob  BLOB,
                        recovered     INTEGER NOT NULL DEFAULT 0,
                        created_at    TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS mayday_digests (
                        id            INTEGER PRIMARY KEY AUTOINCREMENT,
                        vault_id      TEXT NOT NULL,
                        seq_id        INTEGER NOT NULL UNIQUE,
                        substation_id TEXT NOT NULL,
                        node_id       TEXT NOT NULL,
                        tick          INTEGER NOT NULL,
                        event_type    TEXT NOT NULL,
                        payload_json  TEXT NOT NULL,
                        prev_hash     TEXT NOT NULL,
                        curr_hash     TEXT NOT NULL,
                        created_at    TEXT NOT NULL,
                        flushed       INTEGER NOT NULL DEFAULT 0
                    );

                    CREATE TABLE IF NOT EXISTS bus_mule_buffer (
                        id            INTEGER PRIMARY KEY AUTOINCREMENT,
                        bus_id        TEXT NOT NULL,
                        seq_id        INTEGER NOT NULL UNIQUE,
                        substation_id TEXT NOT NULL,
                        node_id       TEXT NOT NULL,
                        tick          INTEGER NOT NULL,
                        event_type    TEXT NOT NULL,
                        payload_json  TEXT NOT NULL,
                        prev_hash     TEXT NOT NULL,
                        curr_hash     TEXT NOT NULL,
                        created_at    TEXT NOT NULL,
                        delivered     INTEGER NOT NULL DEFAULT 0
                    );
                    """
                )

            with self._connect(self.cloud_db_path) as conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS cloud_ledger (
                        seq_id        INTEGER PRIMARY KEY,
                        substation_id TEXT NOT NULL,
                        node_id       TEXT NOT NULL,
                        created_at    TEXT NOT NULL,
                        tick          INTEGER NOT NULL,
                        event_type    TEXT NOT NULL,
                        payload_json  TEXT NOT NULL,
                        prev_hash     TEXT NOT NULL,
                        curr_hash     TEXT NOT NULL,
                        recovery_src  TEXT NOT NULL,
                        received_at   TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS recovery_audit (
                        id            INTEGER PRIMARY KEY AUTOINCREMENT,
                        created_at    TEXT NOT NULL,
                        channel       TEXT NOT NULL,
                        recovered_cnt INTEGER NOT NULL,
                        detail        TEXT NOT NULL
                    );
                    """
                )

    def reset_all(self) -> None:
        """Clear all three SQLite databases for a clean demo run."""
        with self._lock:
            for path, tables in (
                (self.edge_db_path, ("edge_ledger", "fram_capsules")),
                (self.vault_db_path, ("parity_shards", "mayday_digests", "bus_mule_buffer")),
                (self.cloud_db_path, ("cloud_ledger", "recovery_audit")),
            ):
                with self._connect(path) as conn:
                    for table in tables:
                        conn.execute(f"DELETE FROM {table};")
                    conn.execute("DELETE FROM sqlite_sequence;")

    def _last_edge_meta(self, conn: sqlite3.Connection) -> tuple[int, str]:
        row = conn.execute(
            "SELECT seq_id, curr_hash FROM edge_ledger ORDER BY seq_id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return 0, "GENESIS"
        return int(row["seq_id"]), str(row["curr_hash"])

    def record_edge_event(
        self,
        substation_id: str,
        node_id: str,
        tick: int,
        event_type: str,
        payload: dict[str, Any],
        save_fram_pill: bool = True,
        cloud_online: bool = False,
    ) -> dict[str, Any]:
        """Write an event to Edge SQLite WAL + FRAM capsule, and immediately to Cloud if online."""
        with self._lock:
            created_at = _utc_now()
            payload_json = json.dumps(payload, separators=(",", ":"), sort_keys=True)
            with self._connect(self.edge_db_path) as conn:
                last_seq, prev_hash = self._last_edge_meta(conn)
                next_seq = last_seq + 1
                curr_hash = compute_event_hash(
                    next_seq,
                    substation_id,
                    node_id,
                    created_at,
                    event_type,
                    payload_json,
                    prev_hash,
                )
                sync_state = "SYNCED" if cloud_online else "PENDING"
                acked_at = created_at if cloud_online else None
                conn.execute(
                    """
                    INSERT INTO edge_ledger (
                        seq_id, substation_id, node_id, created_at, tick,
                        event_type, payload_json, prev_hash, curr_hash,
                        sync_state, flash_intact, acked_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        next_seq,
                        substation_id,
                        node_id,
                        created_at,
                        tick,
                        event_type,
                        payload_json,
                        prev_hash,
                        curr_hash,
                        sync_state,
                        acked_at,
                    ),
                )
                if save_fram_pill:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO fram_capsules (
                            seq_id, substation_id, node_id, created_at, tick,
                            event_type, payload_json, prev_hash, curr_hash,
                            crushed, harvested
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                        """,
                        (
                            next_seq,
                            substation_id,
                            node_id,
                            created_at,
                            tick,
                            event_type,
                            payload_json,
                            prev_hash,
                            curr_hash,
                            1 if cloud_online else 0,
                        ),
                    )

            event = {
                "seq_id": next_seq,
                "substation_id": substation_id,
                "node_id": node_id,
                "created_at": created_at,
                "tick": tick,
                "event_type": event_type,
                "payload_json": payload_json,
                "prev_hash": prev_hash,
                "curr_hash": curr_hash,
            }

            if cloud_online:
                self._insert_cloud_rows([event], "DIRECT_LIVE")

            return event

    def store_parity_pair(
        self,
        event_a: dict[str, Any],
        event_b: dict[str, Any],
        vault_id: str,
        keep_a_at_vault: bool = False,
        keep_b_at_vault: bool = True,
    ) -> None:
        """Compute XOR RAID parity for two events and store on a dry-zone Perimeter Vault."""
        with self._lock:
            raw_a = pack_event_record(event_a)
            raw_b = pack_event_record(event_b)
            parity = encode_parity_shard(raw_a, raw_b)
            with self._connect(self.vault_db_path) as conn:
                conn.execute(
                    """
                    INSERT INTO parity_shards (
                        vault_id, tick, seq_a, node_a, seq_b, node_b,
                        parity_blob, block_a_blob, block_b_blob, recovered, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        vault_id,
                        event_a["tick"],
                        event_a["seq_id"],
                        event_a["node_id"],
                        event_b["seq_id"],
                        event_b["node_id"],
                        parity,
                        raw_a if keep_a_at_vault else None,
                        raw_b if keep_b_at_vault else None,
                        _utc_now(),
                    ),
                )

    def store_mayday_digest(self, event: dict[str, Any], vault_id: str) -> None:
        """Store a P-wave Mayday / Blast-Radius Escape packet in a dry-zone Perimeter Vault."""
        with self._lock:
            with self._connect(self.vault_db_path) as conn:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO mayday_digests (
                        vault_id, seq_id, substation_id, node_id, tick,
                        event_type, payload_json, prev_hash, curr_hash, created_at, flushed
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (
                        vault_id,
                        event["seq_id"],
                        event["substation_id"],
                        event["node_id"],
                        event["tick"],
                        event["event_type"],
                        event["payload_json"],
                        event["prev_hash"],
                        event["curr_hash"],
                        event["created_at"],
                    ),
                )

    def harvest_to_bus_mule(self, event: dict[str, Any], bus_id: str = "BMTC-500D") -> None:
        """Sweep an isolated node event onto a passing BMTC Bus Data Mule."""
        with self._lock:
            with self._connect(self.vault_db_path) as conn:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO bus_mule_buffer (
                        bus_id, seq_id, substation_id, node_id, tick,
                        event_type, payload_json, prev_hash, curr_hash, created_at, delivered
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (
                        bus_id,
                        event["seq_id"],
                        event["substation_id"],
                        event["node_id"],
                        event["tick"],
                        event["event_type"],
                        event["payload_json"],
                        event["prev_hash"],
                        event["curr_hash"],
                        event["created_at"],
                    ),
                )

    def destroy_node_storage(self, node_ids: list[str], crush_fram: bool = False) -> dict[str, int]:
        """Simulate physical flash destruction (and optionally earthquake FRAM crushing)."""
        if not node_ids:
            return {"flash_lost": 0, "fram_crushed": 0}
        placeholders = ",".join("?" for _ in node_ids)
        with self._lock:
            with self._connect(self.edge_db_path) as conn:
                cur1 = conn.execute(
                    f"UPDATE edge_ledger SET flash_intact = 0 WHERE node_id IN ({placeholders}) AND sync_state = 'PENDING'",
                    tuple(node_ids),
                )
                fram_crushed = 0
                if crush_fram:
                    cur2 = conn.execute(
                        f"UPDATE fram_capsules SET crushed = 1 WHERE node_id IN ({placeholders}) AND harvested = 0",
                        tuple(node_ids),
                    )
                    fram_crushed = cur2.rowcount
                return {"flash_lost": cur1.rowcount, "fram_crushed": fram_crushed}

    def _insert_cloud_rows(self, events: list[dict[str, Any]], recovery_src: str) -> int:
        if not events:
            return 0
        now = _utc_now()
        inserted = 0
        with self._connect(self.cloud_db_path) as conn:
            for ev in events:
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO cloud_ledger (
                        seq_id, substation_id, node_id, created_at, tick,
                        event_type, payload_json, prev_hash, curr_hash,
                        recovery_src, received_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ev["seq_id"],
                        ev["substation_id"],
                        ev["node_id"],
                        ev["created_at"],
                        ev["tick"],
                        ev["event_type"],
                        ev["payload_json"],
                        ev["prev_hash"],
                        ev["curr_hash"],
                        recovery_src,
                        now,
                    ),
                )
                inserted += cur.rowcount
        return inserted

    def _log_audit(self, channel: str, count: int, detail: str) -> None:
        with self._connect(self.cloud_db_path) as conn:
            conn.execute(
                "INSERT INTO recovery_audit (created_at, channel, recovered_cnt, detail) VALUES (?, ?, ?, ?)",
                (_utc_now(), channel, count, detail),
            )

    def sync_pending_from_edge(self) -> dict[str, Any]:
        """2-Phase ACK recovery: flush intact PENDING rows from Edge SQLite WAL to Cloud."""
        with self._lock:
            with self._connect(self.edge_db_path) as econn:
                rows = econn.execute(
                    """
                    SELECT seq_id, substation_id, node_id, created_at, tick,
                           event_type, payload_json, prev_hash, curr_hash
                    FROM edge_ledger
                    WHERE sync_state = 'PENDING' AND flash_intact = 1
                    ORDER BY seq_id ASC
                    """
                ).fetchall()
                events = [dict(r) for r in rows]
                if not events:
                    return {"channel": "EDGE_WAL_SYNC", "recovered": 0, "detail": "No intact pending edge rows."}

                inserted = self._insert_cloud_rows(events, "EDGE_WAL_FLASH")
                now = _utc_now()
                seq_ids = [ev["seq_id"] for ev in events]
                placeholders = ",".join("?" for _ in seq_ids)
                econn.execute(
                    f"UPDATE edge_ledger SET sync_state = 'SYNCED', acked_at = ? WHERE seq_id IN ({placeholders})",
                    (now, *seq_ids),
                )
            detail = f"2-Phase ACK synced {len(events)} intact SQLite WAL rows ({inserted} new in Cloud)."
            self._log_audit("EDGE_WAL_SYNC", inserted, detail)
            return {"channel": "EDGE_WAL_SYNC", "recovered": inserted, "detail": detail}

    def reclaim_from_perimeter_raid(self) -> dict[str, Any]:
        """Solve XOR parity equations + flush P-wave Mayday digests from Dry-Zone Perimeter Vaults."""
        with self._lock:
            with self._connect(self.cloud_db_path) as cconn:
                already_cloud = {
                    int(r["seq_id"]): dict(r)
                    for r in cconn.execute(
                        "SELECT seq_id, substation_id, node_id, created_at, tick, event_type, payload_json, prev_hash, curr_hash FROM cloud_ledger"
                    ).fetchall()
                }
            with self._connect(self.edge_db_path) as econn:
                intact_edge = {
                    int(r["seq_id"]): dict(r)
                    for r in econn.execute(
                        "SELECT seq_id, substation_id, node_id, created_at, tick, event_type, payload_json, prev_hash, curr_hash FROM edge_ledger WHERE flash_intact = 1"
                    ).fetchall()
                }

            known_blocks: dict[int, bytes] = {}
            for seq, ev in {**intact_edge, **already_cloud}.items():
                known_blocks[seq] = pack_event_record(ev)

            solved_events: list[dict[str, Any]] = []
            mayday_events: list[dict[str, Any]] = []

            with self._connect(self.vault_db_path) as vconn:
                shards = vconn.execute("SELECT * FROM parity_shards WHERE recovered = 0").fetchall()
                solved_shard_ids: list[int] = []
                for s in shards:
                    seq_a = int(s["seq_a"])
                    seq_b = int(s["seq_b"])
                    blob_a = s["block_a_blob"] or known_blocks.get(seq_a)
                    blob_b = s["block_b_blob"] or known_blocks.get(seq_b)

                    if seq_a not in already_cloud and blob_a is None and blob_b is not None:
                        rec_raw = recover_from_parity(bytes(s["parity_blob"]), bytes(blob_b), "A")
                        solved_events.append(unpack_event_record(rec_raw))
                        known_blocks[seq_a] = rec_raw
                        solved_shard_ids.append(int(s["shard_id"]))
                    elif seq_b not in already_cloud and blob_b is None and blob_a is not None:
                        rec_raw = recover_from_parity(bytes(s["parity_blob"]), bytes(blob_a), "B")
                        solved_events.append(unpack_event_record(rec_raw))
                        known_blocks[seq_b] = rec_raw
                        solved_shard_ids.append(int(s["shard_id"]))

                if solved_shard_ids:
                    ph = ",".join("?" for _ in solved_shard_ids)
                    vconn.execute(f"UPDATE parity_shards SET recovered = 1 WHERE shard_id IN ({ph})", tuple(solved_shard_ids))

                maydays = vconn.execute("SELECT * FROM mayday_digests WHERE flushed = 0").fetchall()
                mayday_ids: list[int] = []
                for m in maydays:
                    mayday_events.append(
                        {
                            "seq_id": int(m["seq_id"]),
                            "substation_id": m["substation_id"],
                            "node_id": m["node_id"],
                            "created_at": m["created_at"],
                            "tick": int(m["tick"]),
                            "event_type": m["event_type"],
                            "payload_json": m["payload_json"],
                            "prev_hash": m["prev_hash"],
                            "curr_hash": m["curr_hash"],
                        }
                    )
                    mayday_ids.append(int(m["id"]))
                if mayday_ids:
                    ph = ",".join("?" for _ in mayday_ids)
                    vconn.execute(f"UPDATE mayday_digests SET flushed = 1 WHERE id IN ({ph})", tuple(mayday_ids))

            ins_raid = self._insert_cloud_rows(solved_events, "RAID_XOR_SOLVED")
            ins_mayday = self._insert_cloud_rows(mayday_events, "PWAVE_MAYDAY_VAULT")
            total = ins_raid + ins_mayday
            detail = (
                f"Solved {ins_raid} dead-node records via XOR Parity (A=P^B) "
                f"+ flushed {ins_mayday} P-Wave Mayday digests from Dry-Zone Vaults."
            )
            self._log_audit("PERIMETER_RAID", total, detail)
            return {"channel": "PERIMETER_RAID", "recovered": total, "raid_solved": ins_raid, "mayday_flushed": ins_mayday, "detail": detail}

    def deliver_bus_mule_to_cloud(self) -> dict[str, Any]:
        """Flush shards carried out of the dead zone by passing BMTC Bus Mule."""
        with self._lock:
            with self._connect(self.vault_db_path) as vconn:
                rows = vconn.execute("SELECT * FROM bus_mule_buffer WHERE delivered = 0 ORDER BY seq_id ASC").fetchall()
                if not rows:
                    return {"channel": "BUS_MULE", "recovered": 0, "detail": "BMTC Bus Mule buffer empty."}
                events = [
                    {
                        "seq_id": int(r["seq_id"]),
                        "substation_id": r["substation_id"],
                        "node_id": r["node_id"],
                        "created_at": r["created_at"],
                        "tick": int(r["tick"]),
                        "event_type": r["event_type"],
                        "payload_json": r["payload_json"],
                        "prev_hash": r["prev_hash"],
                        "curr_hash": r["curr_hash"],
                    }
                    for r in rows
                ]
                ids = [int(r["id"]) for r in rows]
                ph = ",".join("?" for _ in ids)
                vconn.execute(f"UPDATE bus_mule_buffer SET delivered = 1 WHERE id IN ({ph})", tuple(ids))
            inserted = self._insert_cloud_rows(events, "BUS_MULE_HARVEST")
            detail = f"BMTC-500D Bus Mule exited blackout zone and uploaded {inserted} missing events."
            self._log_audit("BUS_MULE", inserted, detail)
            return {"channel": "BUS_MULE", "recovered": inserted, "detail": detail}

    def harvest_fram_via_nfc_drone(self) -> dict[str, Any]:
        """Inductively read un-crushed IP68 zero-power FRAM capsules from dead/flooded nodes."""
        with self._lock:
            with self._connect(self.edge_db_path) as econn:
                rows = econn.execute(
                    "SELECT * FROM fram_capsules WHERE crushed = 0 AND harvested = 0 ORDER BY seq_id ASC"
                ).fetchall()
                crushed_cnt = int(
                    econn.execute("SELECT COUNT(*) FROM fram_capsules WHERE crushed = 1 AND harvested = 0").fetchone()[0]
                )
                if not rows:
                    return {
                        "channel": "NFC_DRONE_FRAM",
                        "recovered": 0,
                        "crushed_unreadable": crushed_cnt,
                        "detail": f"0 readable FRAM pills remaining ({crushed_cnt} pulverized by quake).",
                    }
                events = [
                    {
                        "seq_id": int(r["seq_id"]),
                        "substation_id": r["substation_id"],
                        "node_id": r["node_id"],
                        "created_at": r["created_at"],
                        "tick": int(r["tick"]),
                        "event_type": r["event_type"],
                        "payload_json": r["payload_json"],
                        "prev_hash": r["prev_hash"],
                        "curr_hash": r["curr_hash"],
                    }
                    for r in rows
                ]
                ids = [int(r["id"]) for r in rows]
                ph = ",".join("?" for _ in ids)
                econn.execute(f"UPDATE fram_capsules SET harvested = 1 WHERE id IN ({ph})", tuple(ids))

            inserted = self._insert_cloud_rows(events, "NFC_FRAM_PILL")
            detail = (
                f"NFC Drone harvested {inserted} records from zero-power FRAM capsules "
                f"({crushed_cnt} capsules physically crushed)."
            )
            self._log_audit("NFC_DRONE_FRAM", inserted, detail)
            return {
                "channel": "NFC_DRONE_FRAM",
                "recovered": inserted,
                "crushed_unreadable": crushed_cnt,
                "detail": detail,
            }

    def record_boundary_physics_fill(self, inferred_events: list[dict[str, Any]]) -> dict[str, Any]:
        """Store Boundary Physics conservation-law reconstructions for silent quake/cataclysm ticks."""
        with self._lock:
            inserted = self._insert_cloud_rows(inferred_events, "BOUNDARY_PHYSICS_INFERRED")
            detail = f"Reconstructed {inserted} blind-zone intervals via Upstream 11kV + Inflow/Outflow balance."
            self._log_audit("BOUNDARY_PHYSICS", inserted, detail)
            return {"channel": "BOUNDARY_PHYSICS", "recovered": inserted, "detail": detail}

    def get_pipeline_snapshot(self) -> dict[str, Any]:
        """Return live telemetry of all 3 storage layers + hash chain audit for the UI."""
        with self._lock:
            with self._connect(self.edge_db_path) as econn:
                edge_rows = [
                    dict(r)
                    for r in econn.execute(
                        "SELECT * FROM edge_ledger ORDER BY seq_id DESC LIMIT 30"
                    ).fetchall()
                ]
                pending_count = int(
                    econn.execute("SELECT COUNT(*) FROM edge_ledger WHERE sync_state = 'PENDING' AND flash_intact = 1").fetchone()[0]
                )
                lost_flash_count = int(
                    econn.execute("SELECT COUNT(*) FROM edge_ledger WHERE flash_intact = 0").fetchone()[0]
                )
                fram_alive = int(
                    econn.execute("SELECT COUNT(*) FROM fram_capsules WHERE crushed = 0 AND harvested = 0").fetchone()[0]
                )
                fram_crushed = int(
                    econn.execute("SELECT COUNT(*) FROM fram_capsules WHERE crushed = 1").fetchone()[0]
                )

            with self._connect(self.vault_db_path) as vconn:
                parity_pending = int(
                    vconn.execute("SELECT COUNT(*) FROM parity_shards WHERE recovered = 0").fetchone()[0]
                )
                mayday_pending = int(
                    vconn.execute("SELECT COUNT(*) FROM mayday_digests WHERE flushed = 0").fetchone()[0]
                )
                bus_pending = int(
                    vconn.execute("SELECT COUNT(*) FROM bus_mule_buffer WHERE delivered = 0").fetchone()[0]
                )
                parity_preview = [
                    {
                        "shard_id": int(r["shard_id"]),
                        "vault_id": r["vault_id"],
                        "pair": f"{r['node_a']}#{r['seq_a']} ^ {r['node_b']}#{r['seq_b']}",
                        "recovered": bool(r["recovered"]),
                        "bytes": len(r["parity_blob"]),
                    }
                    for r in vconn.execute(
                        "SELECT shard_id, vault_id, seq_a, node_a, seq_b, node_b, parity_blob, recovered FROM parity_shards ORDER BY shard_id DESC LIMIT 12"
                    ).fetchall()
                ]

            with self._connect(self.cloud_db_path) as cconn:
                cloud_all = [
                    dict(r)
                    for r in cconn.execute(
                        "SELECT * FROM cloud_ledger ORDER BY seq_id ASC"
                    ).fetchall()
                ]
                audits = [
                    dict(r)
                    for r in cconn.execute(
                        "SELECT * FROM recovery_audit ORDER BY id DESC LIMIT 10"
                    ).fetchall()
                ]

            # Verify hash chain only over real sensor seq_ids (exclude synthetic negative/high physics-fill seq_ids)
            real_cloud = [c for c in cloud_all if int(c["seq_id"]) < 1_000_000]
            chain_report = verify_hash_chain(real_cloud)

            return {
                "edge_wal": {
                    "db_file": self.edge_db_path.name,
                    "pending_intact": pending_count,
                    "flash_destroyed": lost_flash_count,
                    "fram_readable": fram_alive,
                    "fram_crushed": fram_crushed,
                    "recent": edge_rows[:14],
                },
                "escape_fabric": {
                    "db_file": self.vault_db_path.name,
                    "parity_shards_waiting": parity_pending,
                    "mayday_digests_waiting": mayday_pending,
                    "bus_mule_waiting": bus_pending,
                    "recent_shards": parity_preview,
                },
                "cloud_scada": {
                    "db_file": self.cloud_db_path.name,
                    "total_events": len(cloud_all),
                    "last_seq": real_cloud[-1]["seq_id"] if real_cloud else 0,
                    "hash_chain": chain_report,
                    "recent": list(reversed(cloud_all[-16:])),
                    "timeline": cloud_all,
                    "audits": audits,
                },
            }
