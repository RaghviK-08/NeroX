"""Cryptographic hash-chaining and City-Wide XOR RAID parity recovery."""

from __future__ import annotations

import hashlib
import json
import struct
from typing import Any


def compute_event_hash(
    seq_id: int,
    substation_id: str,
    node_id: str,
    created_at: str,
    event_type: str,
    payload_json: str,
    prev_hash: str,
) -> str:
    """Compute a deterministic SHA-256 digest chaining this event to prev_hash."""
    raw = f"{seq_id}|{substation_id}|{node_id}|{created_at}|{event_type}|{payload_json}|{prev_hash}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _xor_buffers(a: bytes, b: bytes) -> bytes:
    """XOR two byte strings of equal length."""
    return bytes(x ^ y for x, y in zip(a, b))


def encode_parity_shard(block_a: bytes, block_b: bytes) -> bytes:
    """Encode two variable-length byte blocks into one length-prefixed XOR parity shard."""
    len_a = len(block_a)
    len_b = len(block_b)
    max_len = max(len_a, len_b)
    padded_a = block_a.ljust(max_len, b"\x00")
    padded_b = block_b.ljust(max_len, b"\x00")
    xored = _xor_buffers(padded_a, padded_b)
    return struct.pack(">II", len_a, len_b) + xored


def recover_from_parity(parity_shard: bytes, surviving_block: bytes, missing_side: str) -> bytes:
    """Reconstruct the missing block ('A' or 'B') from a parity shard and its surviving partner."""
    if len(parity_shard) < 8:
        raise ValueError("Corrupt parity shard: too short")
    len_a, len_b = struct.unpack(">II", parity_shard[:8])
    xored = parity_shard[8:]
    padded_partner = surviving_block.ljust(len(xored), b"\x00")
    recovered_padded = _xor_buffers(xored, padded_partner)
    target_len = len_a if missing_side.upper() == "A" else len_b
    return recovered_padded[:target_len]


def pack_event_record(event: dict[str, Any]) -> bytes:
    """Serialize an event record compactly for LoRa RAID parity sharding."""
    compact = {
        "seq": event["seq_id"],
        "sub": event["substation_id"],
        "node": event["node_id"],
        "ts": event["created_at"],
        "tick": event["tick"],
        "type": event["event_type"],
        "payload": event["payload_json"],
        "prev": event["prev_hash"],
        "hash": event["curr_hash"],
    }
    return json.dumps(compact, separators=(",", ":"), sort_keys=True).encode("utf-8")


def unpack_event_record(raw: bytes) -> dict[str, Any]:
    """Deserialize a recovered RAID parity event back into full event structure."""
    compact = json.loads(raw.decode("utf-8"))
    return {
        "seq_id": compact["seq"],
        "substation_id": compact["sub"],
        "node_id": compact["node"],
        "created_at": compact["ts"],
        "tick": compact["tick"],
        "event_type": compact["type"],
        "payload_json": compact["payload"],
        "prev_hash": compact["prev"],
        "curr_hash": compact["hash"],
    }


def verify_hash_chain(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Verify sequence continuity and cryptographic hash links across recovered events."""
    if not events:
        return {"valid": True, "count": 0, "gaps": [], "broken_hashes": []}

    sorted_events = sorted(events, key=lambda e: e["seq_id"])
    gaps: list[dict[str, int]] = []
    broken_hashes: list[int] = []

    expected_seq = sorted_events[0]["seq_id"]
    prev_hash = "GENESIS"
    if sorted_events[0]["prev_hash"] != "GENESIS" and expected_seq > 1:
        prev_hash = sorted_events[0]["prev_hash"]

    for idx, ev in enumerate(sorted_events):
        seq = ev["seq_id"]
        if idx > 0 and seq != expected_seq:
            gaps.append({"from_seq": expected_seq, "to_seq": seq - 1})
        if idx > 0 and ev["prev_hash"] != prev_hash:
            broken_hashes.append(seq)
        recomputed = compute_event_hash(
            seq,
            ev["substation_id"],
            ev["node_id"],
            ev["created_at"],
            ev["event_type"],
            ev["payload_json"],
            ev["prev_hash"],
        )
        if recomputed != ev["curr_hash"]:
            broken_hashes.append(seq)
        prev_hash = ev["curr_hash"]
        expected_seq = seq + 1

    return {
        "valid": len(gaps) == 0 and len(broken_hashes) == 0,
        "count": len(sorted_events),
        "min_seq": sorted_events[0]["seq_id"],
        "max_seq": sorted_events[-1]["seq_id"],
        "gaps": gaps,
        "broken_hashes": sorted(set(broken_hashes)),
    }
