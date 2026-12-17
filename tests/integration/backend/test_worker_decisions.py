"""Test cho quyết định triển khai 2, 4, 5, 6 của worker (cuối src/backend/README.md, issue #37, #53) trên PostgreSQL thật.

2. Lỗi DB: handle() không cho ACK, không để lại ghi một phần; bản gửi lại sau khi DB phục hồi được ghi đúng một lần.
   Phần ngắt/nối lại broker và broker gửi lại: test_worker_live_mqtt.py (cần Mosquitto).
4. `value` làm tròn về 9 chữ số thập phân trước khi lưu, so sánh duplicate và so ngưỡng alert.
5. `alert_id` = UUIDv5(NAMESPACE_URL, "alert:<message_id>"); `detected_at` = `received_at`.
6. Ngoại lệ ngoài dự kiến: handle() cho ACK (bỏ bản tin), đếm riêng, không ghi một phần, không log payload.
"""
from __future__ import annotations

import json
import logging
import signal
import uuid
from decimal import Decimal
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import Alert, Device, Reading
from worker.consumer import Stats, handle, run

from conftest import utc
from test_worker_ingest import A01, counts, power, send

RECEIVED = "2026-10-27T00:03:00Z"


def _clock(s=RECEIVED):
    return lambda: utc(s)


# --- Quyết định 2: lỗi DB -------------------------------------------------------------------------------------------

def test_db_unreachable_is_not_acked_and_redelivery_is_written_once(db, engine):
    stats = Stats()
    body = json.dumps(power(value=12)).encode()
    dead = create_engine("postgresql+psycopg://nobody@127.0.0.1:1/unreachable_test",
                         connect_args={"connect_timeout": 2})
    try:
        assert handle(dead, stats, A01, body, False, clock=_clock()) is False
    finally:
        dead.dispose()
    assert stats.db_failures == 1 and not stats.counts           # lỗi DB không bị đếm thành rejected
    assert counts(db) == (0, 0)
    # Broker gửi lại cùng bytes sau khi DB phục hồi: ghi một lần, lần gửi lại tiếp theo là duplicate.
    assert handle(engine, stats, A01, body, False, clock=_clock()) is True
    assert handle(engine, stats, A01, body, False, clock=_clock()) is True
    assert stats.counts["accepted"] == 1 and stats.counts["duplicate"] == 1
    assert counts(db) == (1, 1)


def test_db_failure_at_commit_leaves_no_partial_writes(db, engine, monkeypatch):
    stats = Stats()
    body = json.dumps(power(value=12)).encode()              # có alert: reading + alert + devices cùng transaction

    def fail_commit(self):
        raise OperationalError("COMMIT", {}, Exception("connection lost"))
    monkeypatch.setattr(Session, "commit", fail_commit)
    assert handle(engine, stats, A01, body, False, clock=_clock()) is False
    monkeypatch.undo()
    assert stats.db_failures == 1
    assert counts(db) == (0, 0)
    db.expire_all()
    assert db.get(Device, "A-01").last_seen is None
    assert handle(engine, stats, A01, body, False, clock=_clock()) is True
    assert counts(db) == (1, 1) and stats.counts["accepted"] == 1


# --- Quyết định 6: ngoại lệ ngoài dự kiến (issue #53) -----------------------------------------------------------------

@pytest.mark.parametrize("stage", ["before_write", "commit"])
def test_unexpected_error_is_acked_counted_and_leaves_no_trace(db, engine, monkeypatch, caplog, stage):
    stats = Stats()
    payload = power(value=12.345)                            # vượt ngưỡng: reading + alert + devices cùng transaction
    body = json.dumps(payload).encode()

    def boom(*_args, **_kwargs):
        raise RuntimeError(f"boom {body.decode()}")          # nội dung ngoại lệ cố ý chứa payload
    # Alembic (fixture engine) gọi fileConfig() trong tiến trình test và tắt các logger đã có.
    monkeypatch.setattr(logging.getLogger("worker"), "disabled", False)
    with monkeypatch.context() as patch, caplog.at_level(logging.DEBUG, logger="worker"):
        if stage == "before_write":
            patch.setattr("worker.ingest._apply", boom)
        else:
            patch.setattr(Session, "commit", boom)
        assert handle(engine, stats, A01, body, False, clock=_clock()) is True

    assert (stats.unexpected_failures, stats.db_failures) == (1, 0) and not stats.counts
    assert counts(db) == (0, 0)
    db.expire_all()
    device = db.get(Device, "A-01")
    assert device.last_seen is None and device.latest_event_time is None

    [record] = [r for r in caplog.records if r.name == "worker"]
    assert record.levelno == logging.ERROR and record.exc_info is None
    assert "RuntimeError" in record.getMessage() and A01 in record.getMessage()
    for secret in ("boom", payload["message_id"], "12.345", "schema_version"):
        assert secret not in caplog.text

    # Bản tin tiếp theo được xử lý bình thường.
    assert handle(engine, stats, A01, json.dumps(power(value=5)).encode(), False, clock=_clock()) is True
    assert stats.counts["accepted"] == 1 and stats.unexpected_failures == 1


def test_unexpected_failures_are_reported_when_worker_stops(db, database_url, monkeypatch, caplog):
    # Chạy run() thật với client MQTT giả: giao một bản tin gây lỗi rồi gửi SIGTERM, dùng được trên cả Windows và Linux.
    acked = []

    class FakeClient:
        def __init__(self, *_args, **_kwargs): pass
        def connect(self, *_args, **_kwargs): pass
        def disconnect(self): pass
        def loop_stop(self): pass
        def ack(self, mid, qos): acked.append((mid, qos))

        def loop_start(self):
            self.on_message(self, None, SimpleNamespace(topic=A01, payload=b"{}", retain=False, mid=7, qos=1))
            signal.raise_signal(signal.SIGTERM)

    def boom(*_args, **_kwargs):
        raise RuntimeError("boom")
    monkeypatch.setattr("paho.mqtt.client.Client", FakeClient)
    monkeypatch.setattr("worker.consumer.ingest", boom)
    monkeypatch.setattr(logging.getLogger("worker"), "disabled", False)
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("MQTT_HOST", "127.0.0.1")
    handlers = {s: signal.getsignal(s) for s in (signal.SIGTERM, signal.SIGINT)}
    try:
        with caplog.at_level(logging.INFO, logger="worker"):
            assert run() == 0
    finally:
        for number, handler in handlers.items():
            signal.signal(number, handler)
    assert acked == [(7, 1)]
    assert "db_failures=0, unexpected_failures=1" in caplog.records[-1].getMessage()


def test_database_error_is_still_not_acked_or_counted_as_unexpected(db, engine, monkeypatch):
    def fail(*_args, **_kwargs):
        raise OperationalError("SELECT", {}, Exception("connection lost"))
    stats = Stats()
    monkeypatch.setattr("worker.ingest._apply", fail)
    assert handle(engine, stats, A01, json.dumps(power()).encode(), False, clock=_clock()) is False
    assert (stats.db_failures, stats.unexpected_failures) == (1, 0) and not stats.counts
    assert counts(db) == (0, 0)


# --- Quyết định 4: làm tròn 9 chữ số ---------------------------------------------------------------------------------

def test_value_is_stored_rounded_to_9_decimals(db):
    p = power(value=0.1234567891)
    assert send(db, p).status == "accepted"
    assert db.get(Reading, p["message_id"]).value == Decimal("0.123456789")


def test_values_equal_after_rounding_are_duplicate(db):
    p = power(value=0.1234567891)
    assert send(db, p).status == "accepted"
    again = send(db, {**p, "value": 0.1234567894}, received="2026-10-27T00:04:00Z")
    assert again.status == "duplicate"
    db.expire_all()
    assert counts(db) == (1, 0) and db.get(Reading, p["message_id"]).value == Decimal("0.123456789")


def test_values_differing_at_9th_decimal_are_message_id_conflict(db):
    p = power(value=0.1234567891)
    assert send(db, p).status == "accepted"
    r = send(db, {**p, "value": 0.12345679})                 # 0.123456790 sau khi làm tròn
    assert (r.status, r.code) == ("rejected", "MESSAGE_ID_CONFLICT")
    assert db.get(Reading, p["message_id"]).value == Decimal("0.123456789")


@pytest.mark.parametrize("raw,stored", [
    (0.1234567885, Decimal("0.123456788")),                  # hòa -> chữ số chẵn (ROUND_HALF_EVEN, validate.py)
    (0.1234567895, Decimal("0.123456790")),
    (0.0000000005, Decimal("0")),
])
def test_rounding_tie_uses_half_even(db, raw, stored):
    p = power(value=raw)
    assert send(db, p).status == "accepted"
    assert db.get(Reading, p["message_id"]).value == stored


@pytest.mark.parametrize("value,alerts", [(10.0000000004, 0), (10.0000000006, 1)])
def test_threshold_is_compared_after_rounding(db, value, alerts):
    # 10.0000000004 -> 10.000000000 (không > 10); 10.0000000006 -> 10.000000001 (> 10).
    assert send(db, power(value=value)).status == "accepted"
    assert counts(db) == (1, alerts)


# --- Quyết định 5: alert_id và detected_at ---------------------------------------------------------------------------

def test_alert_id_is_uuid5_and_detected_at_is_received_at(db, client):
    p = power("2026-10-27T00:00:30Z", value=12)
    received = "2026-10-27T01:00:00Z"                        # reading late: detected_at khác event_time
    assert send(db, p, received=received).status == "accepted"
    alert = db.scalars(select(Alert)).one()
    expected_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"alert:{p['message_id']}"))
    assert alert.alert_id == expected_id
    assert (alert.message_id, alert.device_id) == (p["message_id"], "A-01")
    assert alert.detected_at == utc(received) and alert.event_time == utc(p["event_time"])
    assert (alert.value_kw, alert.threshold_kw) == (Decimal(12), Decimal(10))

    # Gửi lại muộn hơn: duplicate, không tạo alert mới, không đổi detected_at.
    assert send(db, p, received="2026-10-27T02:00:00Z").status == "duplicate"
    db.expire_all()
    assert [(a.alert_id, a.detected_at) for a in db.scalars(select(Alert))] == [(expected_id, utc(received))]

    data = client.get("/api/v1/alerts").json()["data"]
    assert [d["alert_id"] for d in data] == [expected_id]
    assert utc(data[0]["detected_at"]) == utc(received) and utc(data[0]["event_time"]) == utc(p["event_time"])
