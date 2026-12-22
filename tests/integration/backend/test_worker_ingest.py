"""Integration test cho worker ingestion (issue #37) trên PostgreSQL thật; ma trận theo docs/testing/mvp-acceptance.md.

Không cần broker: kiểm thẳng worker.ingest.ingest() và worker.consumer.handle(). Phần nối Paho/Mosquitto: chưa kiểm ở đây.
"""
from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import Alert, Device, Reading
from worker.consumer import Stats, handle
from worker.ingest import ingest

from conftest import utc

A01 = "campus/v1/BLD-A/A-01/readings"
UUID_N = iter(range(1000, 10**6))


def mid() -> str:
    return f"00000000-0000-4000-8000-{next(UUID_N):012d}"


def power(ev="2026-10-27T00:01:00Z", value=5, device="A-01", building="BLD-A", **extra):
    p = {"schema_version": "1.0", "message_id": mid(), "building_id": building, "device_id": device,
         "event_time": ev, "metric": "power_kw", "value": value}
    p.update(extra)
    return p


def energy(start, ev, value=0.1, device="A-01", building="BLD-A"):
    return {"schema_version": "1.0", "message_id": mid(), "building_id": building, "device_id": device,
            "event_time": ev, "interval_start": start, "metric": "energy_kwh", "value": value}


def send(db, payload, received="2026-10-27T00:03:00Z", topic=None, retained=False):
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    t = topic or f"campus/v1/{payload['building_id']}/{payload['device_id']}/readings" if isinstance(payload, dict) else (topic or A01)
    return ingest(db, t, raw, utc(received), retained)


def counts(db):
    return (db.scalar(select(func.count()).select_from(Reading)), db.scalar(select(func.count()).select_from(Alert)))


def last_seen(db, device="A-01"):
    db.expire_all()
    return db.get(Device, device).last_seen


def test_fixture_valid_ingest_matches_expected_totals(db, client, fixture_data):
    for m in fixture_data["messages"]:
        r = ingest(db, m["topic"], json.dumps(m["payload"]).encode(), utc(m["received_at"]))
        assert r.status == "accepted", (m, r)
    assert counts(db) == (len(fixture_data["messages"]), 2)
    q = fixture_data["query"]
    body = client.get("/api/v1/buildings/summary", params={"start": q["start"], "end": q["end"]}).json()["data"]
    by = {b["building_id"]: b for b in body}
    assert by["BLD-A"]["energy_kwh"] == pytest.approx(0.6, abs=1e-9)
    assert by["BLD-B"]["energy_kwh"] == pytest.approx(0.1, abs=1e-9)
    assert by["BLD-A"]["coverage"] == "complete"


def test_multiple_buildings_stored_and_queryable_by_api(db, client):
    assert send(db, power(building="BLD-A", device="A-01")).status == "accepted"
    assert send(db, power(building="BLD-B", device="B-01")).status == "accepted"
    data = client.get("/api/v1/devices/B-01/readings", params={"metric": "power_kw", "start": "2026-10-27T00:00:00Z",
                                                               "end": "2026-10-27T00:05:00Z"}).json()["data"]
    assert len(data) == 1 and data[0]["building_id"] == "BLD-B"


def test_duplicate_changes_nothing(db):
    p = power(value=12)
    assert send(db, p, received="2026-10-27T00:01:01Z").status == "accepted"
    before, seen = counts(db), last_seen(db)
    again = send(db, dict(reversed(list(p.items()))), received="2026-10-27T00:02:30Z")   # thứ tự key khác
    assert again.status == "duplicate"
    assert counts(db) == before and last_seen(db) == seen == utc("2026-10-27T00:01:01Z")


def test_conflicting_message_id_rejected_original_kept(db):
    p = power(value=12)
    send(db, p)
    r = send(db, {**p, "value": 13})
    assert (r.status, r.code) == ("rejected", "MESSAGE_ID_CONFLICT")
    assert db.get(Reading, p["message_id"]).value == 12


def test_same_device_metric_time_other_id_is_reading_conflict(db):
    send(db, power(value=5))
    r = send(db, power(value=6))
    assert (r.status, r.code) == ("rejected", "READING_CONFLICT")
    assert counts(db)[0] == 1


@pytest.mark.parametrize("mutate,code", [
    (lambda p: p.pop("value"), "MISSING_FIELD"),
    (lambda p: p.update(value="12"), "INVALID_VALUE"),
    (lambda p: p.update(value=True), "INVALID_VALUE"),
    (lambda p: p.update(value=-1), "INVALID_VALUE"),
    (lambda p: p.update(value=None), "INVALID_VALUE"),
    (lambda p: p.update(extra=1), "UNKNOWN_FIELD"),
    (lambda p: p.update(event_time="2026-10-27 00:01:00"), "INVALID_TIMESTAMP"),
    (lambda p: p.update(event_time="2026-10-27T00:01:00+07:00"), "INVALID_TIMESTAMP"),
    (lambda p: p.update(event_time="2026-10-27T00:03:06Z"), "FUTURE_EVENT_TIME"),
    (lambda p: p.update(schema_version="2.0"), "INVALID_SCHEMA_VERSION"),
    (lambda p: p.update(metric="voltage"), "INVALID_METRIC"),
    (lambda p: p.update(message_id="not-a-uuid"), "INVALID_MESSAGE_ID"),
    (lambda p: p.update(device_id="A 01"), "INVALID_ID"),
    (lambda p: p.update(interval_start="2026-10-27T00:00:00Z"), "INVALID_INTERVAL"),
    (lambda p: p.update(device_id="Z-99"), "TOPIC_MISMATCH"),
])
def test_invalid_payload_rejected_without_side_effects(db, mutate, code):
    p = power(value=12)
    mutate(p)
    before, seen = counts(db), last_seen(db)
    r = ingest(db, A01, json.dumps(p).encode(), utc("2026-10-27T00:03:00Z"))
    assert (r.status, r.code) == ("rejected", code)
    assert counts(db) == before and last_seen(db) == seen


@pytest.mark.parametrize("raw,code", [
    (b'{"a":', "INVALID_JSON"),
    (b"\xff\xfe", "INVALID_JSON"),
    (b"[1]", "INVALID_JSON"),
    (b'{"value": NaN}', "INVALID_VALUE"),
    (b'{"value": Infinity}', "INVALID_VALUE"),
    (b'{"value": 1, "value": 2}', "INVALID_JSON"),
    (b"{" + b" " * 5000 + b"}", "PAYLOAD_TOO_LARGE"),
])
def test_malformed_raw_payloads(db, raw, code):
    r = ingest(db, A01, raw, utc("2026-10-27T00:03:00Z"))
    assert (r.status, r.code) == ("rejected", code)
    assert counts(db) == (0, 0)


@pytest.mark.parametrize("number", [
    "1e99999999999999999999",       # số mũ vượt phạm vi của Decimal: lỗi ngay khi chuyển số
    "-1e99999999999999999999",
    "1e-99999999999999999999",
    "0e99999999999999999999",
    "1e999999",                     # Decimal biểu diễn được nhưng vượt giới hạn lưu trữ
])
def test_number_with_extreme_exponent_is_invalid_value_without_side_effects(db, number):
    # Ghép số vào JSON dạng chữ: json.dumps() không sinh được các số này.
    raw = json.dumps(power(value=0)).replace('"value": 0', f'"value": {number}').encode()
    assert number.encode() in raw
    state = _device_state(db)
    r = ingest(db, A01, raw, utc("2026-10-27T00:03:00Z"))
    assert (r.status, r.code) == ("rejected", "INVALID_VALUE")
    assert counts(db) == (0, 0) and _device_state(db) == state


def _raw_power_with_value(number: str) -> bytes:
    # Ghép số dạng chữ vào JSON để không đi qua float (json.dumps không giữ được 9 chữ số thập phân ở mức 10^14).
    raw = json.dumps(power(value=0)).replace('"value": 0', f'"value": {number}').encode()
    assert number.encode() in raw
    return raw


def test_value_just_below_max_value_cap_is_accepted_and_stored_exactly(db):
    # MAX_VALUE = 10^14 (validate.py, so sánh `value >= MAX_VALUE`): cap kỹ thuật MVP, chưa thuộc contract.
    # Giá trị lớn nhất biểu diễn được ở scale 9 mà vẫn nhỏ hơn cap.
    r = ingest(db, A01, _raw_power_with_value("99999999999999.999999999"), utc("2026-10-27T00:03:00Z"))
    assert r.status == "accepted"
    db.expire_all()
    stored = db.scalars(select(Reading.value)).all()
    assert stored == [Decimal("99999999999999.999999999")]


@pytest.mark.parametrize("number", [
    "100000000000000",          # đúng bằng cap, JSON integer (Python int)
    "100000000000000.0",        # đúng bằng cap, JSON số thực (Decimal qua parse_float)
    "1E14",                     # đúng bằng cap, dạng số mũ
])
def test_value_equal_to_max_value_cap_is_invalid_value_without_side_effects(db, number):
    state = _device_state(db)
    r = ingest(db, A01, _raw_power_with_value(number), utc("2026-10-27T00:03:00Z"))
    assert (r.status, r.code) == ("rejected", "INVALID_VALUE")
    assert counts(db) == (0, 0) and _device_state(db) == state


def test_topic_mismatch_unknown_device_and_retained(db):
    p = power()
    assert send(db, p, topic="campus/v1/BLD-B/A-01/readings").code == "TOPIC_MISMATCH"
    assert send(db, p, topic="campus/v2/BLD-A/A-01/readings").code == "TOPIC_MISMATCH"
    assert send(db, p, retained=True).code == "RETAINED_MESSAGE"
    unknown = power(device="Z-99")
    assert send(db, unknown).code == "UNKNOWN_DEVICE"
    wrong_building = power(device="B-01", building="BLD-A")
    assert send(db, wrong_building).code == "UNKNOWN_DEVICE"
    assert counts(db) == (0, 0)


def test_energy_requires_interval_and_ordered_bounds(db):
    p = energy("2026-10-27T00:00:00Z", "2026-10-27T00:01:00Z")
    p.pop("interval_start")
    assert send(db, p).code == "MISSING_FIELD"
    assert send(db, energy("2026-10-27T00:01:00Z", "2026-10-27T00:01:00Z")).code == "INVALID_INTERVAL"


def test_overlap_rejected_adjacent_allowed(db):
    assert send(db, energy("2026-10-27T00:00:00Z", "2026-10-27T00:01:00Z")).status == "accepted"
    r = send(db, energy("2026-10-27T00:00:30Z", "2026-10-27T00:01:30Z"))
    assert (r.status, r.code) == ("rejected", "INTERVAL_OVERLAP")
    assert send(db, energy("2026-10-27T00:01:00Z", "2026-10-27T00:02:00Z")).status == "accepted"
    assert counts(db)[0] == 2


def test_out_of_order_flag_and_latest_event_time_not_regressing(db):
    send(db, power("2026-10-27T00:03:00Z"), received="2026-10-27T00:03:01Z")
    send(db, power("2026-10-27T00:02:00Z"), received="2026-10-27T00:03:01Z")
    rows = {r.event_time: r for r in db.scalars(select(Reading))}
    assert rows[utc("2026-10-27T00:02:00Z")].is_out_of_order is True
    assert rows[utc("2026-10-27T00:02:00Z")].is_late is False       # age 61s <= 120s
    assert rows[utc("2026-10-27T00:03:00Z")].is_out_of_order is False
    db.expire_all()
    assert db.get(Device, "A-01").latest_event_time == utc("2026-10-27T00:03:00Z")


def test_late_boundary_and_event_time_preserved(db):
    ev = utc("2026-10-27T00:00:00Z")
    r1 = send(db, power("2026-10-27T00:00:00Z"), received="2026-10-27T00:02:00Z")
    r2 = send(db, power("2026-10-27T00:00:01Z"), received=(utc("2026-10-27T00:00:01Z") + timedelta(seconds=120, microseconds=1)).isoformat().replace("+00:00", "Z"))
    assert (r1.status, r2.status) == ("accepted", "accepted")
    first = db.scalars(select(Reading).where(Reading.event_time == ev)).one()
    second = db.scalars(select(Reading).where(Reading.event_time == utc("2026-10-27T00:00:01Z"))).one()
    assert first.is_late is False and second.is_late is True
    late = send(db, power("2026-10-27T00:00:30Z", value=11), received="2026-10-27T01:00:00Z")
    assert late.status == "accepted"
    row = db.scalars(select(Reading).where(Reading.event_time == utc("2026-10-27T00:00:30Z"))).one()
    assert row.is_late and row.event_time == utc("2026-10-27T00:00:30Z")
    assert db.scalar(select(func.count()).select_from(Alert)) == 1       # late vẫn sinh alert


@pytest.mark.parametrize("value,alerts", [(9.9, 0), (10, 0), (10.1, 1)])
def test_threshold_only_strictly_above_creates_alert(db, value, alerts):
    send(db, power(value=value))
    assert counts(db) == (1, alerts)


def test_energy_never_creates_alert(db):
    send(db, energy("2026-10-27T00:00:00Z", "2026-10-27T00:01:00Z", value=500))
    assert counts(db) == (1, 0)


def test_last_seen_and_resume_after_offline(db):
    send(db, power("2026-10-27T00:00:00Z"), received="2026-10-27T00:00:01Z")
    assert last_seen(db) == utc("2026-10-27T00:00:01Z")
    bad = power("2026-10-27T00:09:00Z", value="x")
    send(db, bad, received="2026-10-27T00:10:00Z")                          # invalid không phục hồi
    assert last_seen(db) == utc("2026-10-27T00:00:01Z")
    send(db, power("2026-10-27T00:10:00Z"), received="2026-10-27T00:10:01Z")
    assert last_seen(db) == utc("2026-10-27T00:10:01Z")


def test_value_precision_normalised_and_duplicate_still_detected(db):
    p = power(value=0.1234567891)
    assert send(db, p).status == "accepted"
    assert send(db, p).status == "duplicate"


def test_database_failure_is_not_swallowed_and_not_acked(db, engine, monkeypatch):
    stats = Stats()

    def boom(*a, **k):
        raise OperationalError("stmt", {}, Exception("db down"))
    monkeypatch.setattr("worker.consumer.ingest", boom)
    ack = handle(engine, stats, A01, json.dumps(power()).encode(), False)
    assert ack is False and stats.db_failures == 1 and counts(db) == (0, 0)


def test_database_error_on_insert_does_not_log_payload(db, engine, monkeypatch, caplog):
    # INSERT lỗi thật: SQLAlchemy ghép [parameters: ...] và PostgreSQL ghép DETAIL vào nội dung lỗi.
    stats = Stats()
    payload = power(value=12.345)
    # Alembic (fixture engine) gọi fileConfig() trong tiến trình test và tắt các logger đã có.
    monkeypatch.setattr(logging.getLogger("worker"), "disabled", False)
    with engine.begin() as connection:
        connection.execute(text("ALTER TABLE readings ADD CONSTRAINT test_insert_fails CHECK (value < 0) NOT VALID"))
    try:
        with caplog.at_level(logging.DEBUG, logger="worker"):
            ack = handle(engine, stats, A01, json.dumps(payload).encode(), False)
    finally:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE readings DROP CONSTRAINT test_insert_fails"))

    for name, leaked in (("message_id", payload["message_id"]), ("value", "12.345"), ("DETAIL", "Failing row")):
        assert leaked not in caplog.text, f"log lộ {name}"
    [record] = [r for r in caplog.records if r.name == "worker"]
    assert record.levelno == logging.ERROR
    for expected in ("IntegrityError", "CheckViolation", A01):
        assert expected in record.getMessage()
    assert ack is False and stats.db_failures == 1 and not stats.counts
    assert counts(db) == (0, 0) and last_seen(db) is None


def test_handle_acks_rejected_and_counts_by_code(db, engine):
    stats = Stats()
    assert handle(engine, stats, A01, b"not json", False) is True
    assert handle(engine, stats, A01, json.dumps(power(), ).encode(), False, clock=lambda: utc("2026-10-27T00:03:00Z")) is True
    assert stats.counts["rejected:INVALID_JSON"] == 1 and stats.counts["accepted"] == 1


def test_disabled_rejects_new_reading_but_preserves_existing_history(db, client):
    previous = power("2026-10-27T00:01:00Z", value=12)
    assert send(db, previous, received="2026-10-27T00:01:01Z").status == "accepted"
    before = counts(db)
    device = db.get(Device, "A-01")
    previous_seen, previous_event = device.last_seen, device.latest_event_time
    device.enabled = False
    db.commit()

    rejected = power("2026-10-27T00:02:00Z", value=25)
    result = send(db, rejected, received="2026-10-27T00:02:01Z")
    assert (result.status, result.code) == ("rejected", "DEVICE_DISABLED")
    assert counts(db) == before == (1, 1)
    assert db.get(Reading, rejected["message_id"]) is None
    db.expire_all()
    device = db.get(Device, "A-01")
    assert (device.last_seen, device.latest_event_time) == (previous_seen, previous_event)
    response = client.get("/api/v1/devices/A-01/readings", params={
        "metric": "power_kw", "start": "2026-10-27T00:00:00Z", "end": "2026-10-27T00:03:00Z"})
    assert response.status_code == 200
    assert [item["message_id"] for item in response.json()["data"]] == [previous["message_id"]]


def test_disabled_replay_is_rejected_without_changing_history(db):
    previous = power(value=12)
    assert send(db, previous).status == "accepted"
    device = db.get(Device, "A-01")
    device.enabled = False
    db.commit()
    result = send(db, previous)
    assert (result.status, result.code) == ("rejected", "DEVICE_DISABLED")
    assert counts(db) == (1, 1)


def test_reenabled_device_processes_backlog_and_preserves_dedup_and_history(db, client):
    original = power("2026-10-27T00:02:00Z", value=12)
    assert send(db, original, received="2026-10-27T00:02:01Z").status == "accepted"
    device = db.get(Device, "A-01")
    device.enabled = False
    db.commit()
    old = power("2026-10-27T00:01:00Z", value=14)
    assert (result := send(db, old, received="2026-10-27T00:03:00Z")).code == "DEVICE_DISABLED"
    assert result.status == "rejected" and counts(db) == (1, 1)
    assert send(db, original).code == "DEVICE_DISABLED"

    # Prepare the queued payload while disabled; its first delivery occurs after re-enabling.
    backlog = power("2026-10-27T00:03:00Z", value=15)
    device = db.get(Device, "A-01")
    device.enabled = True
    db.commit()
    later = power("2026-10-27T00:04:00Z", value=5)
    assert send(db, later, received="2026-10-27T00:04:01Z").status == "accepted"
    assert send(db, backlog, received="2026-10-27T00:10:00Z").status == "accepted"
    row = db.get(Reading, backlog["message_id"])
    assert row.is_late is True and row.is_out_of_order is True
    assert send(db, backlog, received="2026-10-27T00:11:00Z").status == "duplicate"
    assert send(db, original, received="2026-10-27T00:11:00Z").status == "duplicate"
    assert counts(db) == (3, 2)
    response = client.get("/api/v1/devices/A-01/readings", params={
        "metric": "power_kw", "start": "2026-10-27T00:00:00Z", "end": "2026-10-27T00:05:00Z"})
    assert response.status_code == 200
    assert [item["message_id"] for item in response.json()["data"]] == [original["message_id"], backlog["message_id"], later["message_id"]]


@pytest.mark.parametrize("enabled,expected", [(False, "rejected"), (True, "accepted")])
def test_concurrent_registry_update_is_observed_after_row_lock(db, engine, enabled, expected):
    # Hold the state update uncommitted while a separate worker transaction attempts ingest.
    db.commit()
    pid_queue = Queue()
    payload = power(value=12)

    def run_ingest():
        with Session(engine) as session:
            pid_queue.put(session.scalar(text("SELECT pg_backend_pid()")))
            return send(session, payload)

    with engine.connect() as updater, ThreadPoolExecutor(max_workers=1) as pool:
        tx = updater.begin()
        try:
            updater.execute(text("UPDATE devices SET enabled=:enabled WHERE device_id='A-01'"), {"enabled": enabled})
            future = pool.submit(run_ingest)
            pid = pid_queue.get(timeout=5)
            deadline = time.monotonic() + 5
            with engine.connect() as observer:
                while time.monotonic() < deadline:
                    if observer.scalar(text("SELECT cardinality(pg_blocking_pids(:pid))"), {"pid": pid}):
                        break
                    time.sleep(0.05)
                else:
                    pytest.fail("worker did not wait for registry row lock")
            tx.commit()
            result = future.result(timeout=10)
        finally:
            if tx.is_active:
                tx.rollback()
    assert result.status == expected
    if not enabled:
        assert result.code == "DEVICE_DISABLED"
    with Session(engine) as verify:
        assert counts(verify) == ((1, 1) if enabled else (0, 0))


def _disable(db, device="A-01"):
    db.get(Device, device).enabled = False
    db.commit()


def test_disabled_device_with_invalid_schema_reports_validation_error_first(db):
    # Thứ tự contract: size/JSON/schema -> topic/registry; lỗi schema được báo trước DEVICE_DISABLED.
    _disable(db)
    seen = last_seen(db)
    r = send(db, power(value="12"))
    assert (r.status, r.code) == ("rejected", "INVALID_VALUE")
    r = send(db, power(schema_version="2.0"))
    assert (r.status, r.code) == ("rejected", "INVALID_SCHEMA_VERSION")
    assert counts(db) == (0, 0) and last_seen(db) == seen


def test_disabled_device_with_wrong_building_reports_unknown_device(db):
    # Topic khớp payload nhưng mapping registry sai: UNKNOWN_DEVICE được kiểm tra trước enabled.
    _disable(db)
    seen = last_seen(db)
    r = send(db, power(device="A-01", building="BLD-B"))
    assert (r.status, r.code) == ("rejected", "UNKNOWN_DEVICE")
    assert counts(db) == (0, 0) and last_seen(db) == seen


def _device_state(db, device="A-01"):
    db.expire_all()
    d = db.get(Device, device)
    return d.last_seen, d.latest_event_time


@pytest.mark.parametrize("case,code", [
    ("retained", "RETAINED_MESSAGE"),
    ("oversized", "PAYLOAD_TOO_LARGE"),
    ("future", "FUTURE_EVENT_TIME"),
    ("topic", "TOPIC_MISMATCH"),
    ("message_id_conflict", "DEVICE_DISABLED"),
    ("reading_conflict", "DEVICE_DISABLED"),
    ("overlap", "DEVICE_DISABLED"),
])
def test_disabled_error_order_against_contract(db, case, code):
    # Thứ tự contract: size/JSON/schema -> topic/registry -> idempotency -> interval.
    # Lỗi trước registry được báo trước DEVICE_DISABLED; lỗi idempotency/interval bị DEVICE_DISABLED che.
    stored_power = power("2026-10-27T00:01:00Z", value=12)
    stored_energy = energy("2026-10-27T00:00:00Z", "2026-10-27T00:01:00Z")
    assert send(db, stored_power, received="2026-10-27T00:01:01Z").status == "accepted"
    assert send(db, stored_energy, received="2026-10-27T00:01:01Z").status == "accepted"
    _disable(db)
    before, state = counts(db), _device_state(db)
    if case == "retained":
        r = send(db, power(), retained=True)
    elif case == "oversized":
        r = ingest(db, A01, b"{" + b" " * 5000 + b"}", utc("2026-10-27T00:03:00Z"))
    elif case == "future":
        r = send(db, power("2026-10-27T00:03:06Z"))
    elif case == "topic":
        r = send(db, power(), topic="campus/v1/BLD-B/A-01/readings")
    elif case == "message_id_conflict":
        r = send(db, {**stored_power, "value": 13})
    elif case == "reading_conflict":
        r = send(db, power("2026-10-27T00:01:00Z", value=6))
    else:
        r = send(db, energy("2026-10-27T00:00:30Z", "2026-10-27T00:01:30Z"))
    assert (r.status, r.code) == ("rejected", code)
    assert counts(db) == before == (2, 1) and _device_state(db) == state


def test_duplicate_does_not_change_latest_event_time_last_seen_or_flags(db):
    old = power("2026-10-27T00:01:00Z")
    new = power("2026-10-27T00:03:00Z")
    assert send(db, old, received="2026-10-27T00:01:01Z").status == "accepted"
    assert send(db, new, received="2026-10-27T00:03:01Z").status == "accepted"
    state = _device_state(db)
    assert state == (utc("2026-10-27T00:03:01Z"), utc("2026-10-27T00:03:00Z"))
    # Bản gửi lại của reading cũ, nhận sau reading mới và rất muộn: không đổi gì.
    assert send(db, old, received="2026-10-27T01:00:00Z").status == "duplicate"
    assert send(db, new, received="2026-10-27T01:00:00Z").status == "duplicate"
    assert _device_state(db) == state and counts(db) == (2, 0)
    flags = {r.message_id: (r.is_late, r.is_out_of_order, r.received_at) for r in db.scalars(select(Reading))}
    assert flags == {old["message_id"]: (False, False, utc("2026-10-27T00:01:01Z")),
                     new["message_id"]: (False, False, utc("2026-10-27T00:03:01Z"))}


def test_out_of_order_is_tracked_per_metric(db):
    received = "2026-10-27T00:04:00Z"
    steps = [
        (power("2026-10-27T00:03:00Z"), False),
        (energy("2026-10-27T00:01:00Z", "2026-10-27T00:02:00Z"), False),   # sớm hơn power nhưng khác metric
        (power("2026-10-27T00:02:00Z"), True),
        (energy("2026-10-27T00:00:00Z", "2026-10-27T00:01:00Z"), True),
        (energy("2026-10-27T00:02:00Z", "2026-10-27T00:03:00Z"), False),
    ]
    for payload, _ in steps:
        assert send(db, payload, received=received).status == "accepted"
    db.expire_all()
    for payload, expected in steps:
        assert db.get(Reading, payload["message_id"]).is_out_of_order is expected, payload
    # latest_event_time của device là max trên mọi metric.
    assert _device_state(db) == (utc(received), utc("2026-10-27T00:03:00Z"))


@pytest.mark.parametrize("mutate,code", [
    (lambda p: p.update(event_time="2026-02-30T00:00:00Z"), "INVALID_TIMESTAMP"),        # đúng mẫu, ngày không có
    (lambda p: p.update(event_time="2026-10-27T00:01:00.1234567Z"), "INVALID_TIMESTAMP"),  # quá microsecond
    (lambda p: p.update(event_time=1761523260), "INVALID_TIMESTAMP"),
    (lambda p: p.update(message_id="zzzzzzzz-zzzz-zzzz-zzzz-zzzzzzzzzzzz"), "INVALID_MESSAGE_ID"),  # đủ 36 ký tự
    (lambda p: p.update(message_id=1), "INVALID_MESSAGE_ID"),
    (lambda p: p.update(building_id="B" * 65), "INVALID_ID"),
    (lambda p: p.update(device_id=""), "INVALID_ID"),
    (lambda p: p.update(metric=1), "INVALID_METRIC"),
    (lambda p: p.update(value=10**14), "INVALID_VALUE"),
    (lambda p: p.pop("message_id"), "MISSING_FIELD"),
])
def test_validation_error_branches_without_side_effects(db, mutate, code):
    # Bổ sung các nhánh raise chưa có test trong worker/validate.py.
    p = power(value=12)
    mutate(p)
    before, state = counts(db), _device_state(db)
    r = ingest(db, A01, json.dumps(p).encode(), utc("2026-10-27T00:03:00Z"))
    assert (r.status, r.code) == ("rejected", code)
    assert counts(db) == before and _device_state(db) == state


def test_energy_interval_start_bad_timestamp_is_invalid_timestamp(db):
    p = energy("2026-10-27T00:00:00+00:00", "2026-10-27T00:01:00Z")
    assert send(db, p).code == "INVALID_TIMESTAMP"
    assert counts(db) == (0, 0)
