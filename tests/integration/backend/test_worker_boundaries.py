"""Test biên của worker ingestion (issue #37), bổ sung ma trận docs/testing/mvp-acceptance.md.

Kiểm thẳng worker.ingest.ingest() trên PostgreSQL thật như test_worker_ingest.py (dùng lại helper của tệp đó); trạng thái
device đọc qua API GET /api/v1/devices với clock cố định. Không cần broker, không phụ thuộc hệ điều hành.
"""
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.models import Device, Reading

from conftest import utc
from test_worker_ingest import counts, last_seen, power, send


def _padded(payload: dict, size: int) -> bytes:
    """JSON hợp lệ dài đúng `size` byte: chèn khoảng trắng sau '{' (khoảng trắng JSON không đổi nội dung)."""
    raw = json.dumps(payload).encode()
    assert len(raw) <= size
    return b"{" + b" " * (size - len(raw)) + raw[1:]


def _device(client, device_id="A-01") -> dict:
    return next(d for d in client.get("/api/v1/devices").json()["data"] if d["device_id"] == device_id)


# --- (1) Giới hạn 4096 byte (mvp-mqtt.md: "tối đa 4096 bytes") -------------------------------------------------------

def test_payload_of_exactly_4096_bytes_is_accepted(db):
    raw = _padded(power(), 4096)
    assert len(raw) == 4096
    r = send(db, raw)
    assert r.status == "accepted", r
    assert counts(db) == (1, 0)


def test_payload_of_4097_bytes_is_rejected_without_side_effects(db):
    raw = _padded(power(), 4097)
    assert len(raw) == 4097
    seen = last_seen(db)
    r = send(db, raw)
    assert (r.status, r.code) == ("rejected", "PAYLOAD_TOO_LARGE")
    assert counts(db) == (0, 0) and last_seen(db) == seen


# --- (2) event_time tối đa received_at + 5 s (mvp-mqtt.md: "reject > received_at+5s") -------------------------------

def test_event_time_exactly_5_seconds_ahead_is_accepted(db):
    r = send(db, power("2026-10-27T00:03:05Z"), received="2026-10-27T00:03:00Z")
    assert r.status == "accepted", r


def test_event_time_5_seconds_and_1_microsecond_ahead_is_rejected(db):
    r = send(db, power("2026-10-27T00:03:05.000001Z"), received="2026-10-27T00:03:00Z")
    assert (r.status, r.code) == ("rejected", "FUTURE_EVENT_TIME")
    assert counts(db) == (0, 0)


# --- (3) Reading late không làm latest_event_time lùi (ma trận: "Late ... latest không lùi") ----------------------

def test_late_reading_does_not_move_latest_event_time_back(db):
    assert send(db, power("2026-10-27T00:05:00Z"), received="2026-10-27T00:05:01Z").status == "accepted"
    late = power("2026-10-27T00:00:00Z")
    assert send(db, late, received="2026-10-27T00:10:00Z").status == "accepted"   # tuổi 600 s > 2*60 s
    db.expire_all()
    row = db.get(Reading, late["message_id"])
    assert row.is_late is True and row.event_time == utc("2026-10-27T00:00:00Z")
    dev = db.get(Device, "A-01")
    assert dev.latest_event_time == utc("2026-10-27T00:05:00Z")                  # không lùi về 00:00:00
    assert dev.last_seen == utc("2026-10-27T00:10:00Z")                          # last_seen theo received_at


# --- (4) Trạng thái qua API: offline -> invalid/duplicate không phục hồi -> reading hợp lệ thì online ---------------

def test_api_status_recovers_only_after_valid_reading_through_worker(db, client, clock):
    first = power("2026-10-27T00:00:00Z")
    assert send(db, first, received="2026-10-27T00:00:01Z").status == "accepted"
    clock.value = utc("2026-10-27T00:10:00Z")                                     # 599 s >= 3*60 s
    assert _device(client)["status"] == "offline"

    bad = power("2026-10-27T00:09:59Z", value="x")
    assert send(db, bad, received="2026-10-27T00:10:00Z").code == "INVALID_VALUE"
    assert _device(client)["status"] == "offline"

    assert send(db, first, received="2026-10-27T00:10:00Z").status == "duplicate"
    assert _device(client)["status"] == "offline"
    assert last_seen(db) == utc("2026-10-27T00:00:01Z")

    assert send(db, power("2026-10-27T00:09:59Z"), received="2026-10-27T00:10:00Z").status == "accepted"
    a1 = _device(client)
    assert (a1["status"], a1["data_stale"]) == ("online", False)
    assert db.scalar(select(Reading.message_id).where(Reading.message_id == bad["message_id"])) is None
