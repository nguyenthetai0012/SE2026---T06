"""Test worker qua broker Mosquitto thật (issue #37): publish QoS 1 -> worker.consumer -> PostgreSQL.

Cần lệnh `mosquitto` trong PATH. Thiếu broker thì bỏ qua với lý do rõ; đặt REQUIRE_MQTT_BROKER=1 (ví dụ trong CI) để
biến việc thiếu broker thành lỗi. Broker chỉ nghe 127.0.0.1 trên cổng tự chọn, ẩn danh, không lưu đĩa.
Lỗi DB được tạo bằng khóa bảng devices cộng statement_timeout ngắn của worker (không dừng PostgreSQL); kịch bản
dừng hẳn PostgreSQL giữa chừng vẫn mới chạy tay (xem src/backend/README.md).
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from unittest.mock import Mock

import pytest
from sqlalchemy import text

BACKEND = Path(__file__).resolve().parents[3] / "src" / "backend"
FAULTY_WORKER = Path(__file__).with_name("faulty_worker.py")

# Chỉ trong tiến trình test: chạy consumer thật, bổ sung callback SUBACK bằng API công khai của Paho.
# Log on_connect của production chỉ chứng minh đã gọi subscribe(), chưa chứng minh broker đã chấp nhận.
READY_TAG = "WORKER_TEST_READY"
WORKER_BOOTSTRAP = """
import os
import runpy
import sys
import paho.mqtt.client as mqtt
from worker import consumer

class ReadyClient(mqtt.Client):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.on_subscribe = self.subscribed

    def subscribed(self, client, userdata, mid, reason_codes, properties):
        if [code.value for code in reason_codes] == [1]:
            print('WORKER_TEST_READY ' + os.environ['WORKER_TEST_START_ID'], flush=True)

mqtt.Client = ReadyClient
command = sys.argv[1:]
if command == ['-m', 'worker.consumer']:
    raise SystemExit(consumer.run())
# Fault injection vẫn chạy qua worker.args, sau khi cài callback readiness.
sys.argv = command
runpy.run_path(command[0], run_name='__main__')
"""


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def broker():
    if os.environ.get("MQTT_TEST_EXTERNAL") == "1":
        port = int(os.environ.get("MQTT_TEST_PORT", "1883"))
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            pytest.fail(f"MQTT_TEST_EXTERNAL=1 nhưng broker không mở cổng 127.0.0.1:{port}")
        yield port
        return

    exe = shutil.which("mosquitto")
    if exe is None:
        if os.environ.get("REQUIRE_MQTT_BROKER") == "1":
            pytest.fail("Thiếu lệnh mosquitto nhưng REQUIRE_MQTT_BROKER=1")
        pytest.skip("không có lệnh mosquitto trong PATH (đặt REQUIRE_MQTT_BROKER=1 để coi là lỗi)")
    port = _free_port()
    fd, config_path = tempfile.mkstemp(prefix="app05-mosquitto-", suffix=".conf")
    conf = Path(config_path)
    proc = None
    broker_log = tempfile.TemporaryFile(mode="w+t", encoding="utf-8")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as config:
            config.write(f"listener {port} 127.0.0.1\nallow_anonymous true\npersistence false\n")
        # Mosquitto may drop privileges to its service account after reading
        # the config. Put the non-secret config in the shared temp directory
        # and make only this file readable so that account can open it.
        if os.name != "nt":
            conf.chmod(0o644)
        proc = subprocess.Popen([exe, "-c", str(conf)], stdout=broker_log, stderr=subprocess.STDOUT)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                if proc.poll() is not None:
                    broker_log.flush()
                    broker_log.seek(0)
                    pytest.fail(f"mosquitto thoát với mã {proc.returncode}: {broker_log.read()[-2000:]}")
                time.sleep(0.1)
        else:
            broker_log.flush()
            broker_log.seek(0)
            pytest.fail(f"mosquitto không mở cổng: {broker_log.read()[-2000:]}")
        yield port
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        conf.unlink(missing_ok=True)
        broker_log.close()


class Worker:
    # Ghi file thay vì PIPE chưa được drain: worker từng bị kẹt ghi log trên Windows với PIPE.
    def __init__(self, port: int, database_url: str, log_path: Path):
        self.env = {**os.environ, "DATABASE_URL": database_url, "MQTT_HOST": "127.0.0.1", "MQTT_PORT": str(port),
                    "MQTT_CLIENT_ID": f"test-{uuid.uuid4().hex[:8]}", "PYTHONPATH": str(BACKEND)}
        self.args = ["-m", "worker.consumer"]
        self.proc: subprocess.Popen | None = None
        self.log_path = log_path
        self.log = ""
        self._out = None
        self._log_offset = 0
        self._start_id = ""

    def start(self):
        self._start_id = uuid.uuid4().hex
        self._log_offset = self.log_path.stat().st_size if self.log_path.exists() else 0
        self._out = open(self.log_path, "ab")     # nối tiếp qua các lần start/stop của cùng một test
        env = {**self.env, "WORKER_TEST_START_ID": self._start_id}
        self.proc = subprocess.Popen([sys.executable, "-c", WORKER_BOOTSTRAP, *self.args], cwd=BACKEND, env=env,
                                     stdout=self._out, stderr=subprocess.STDOUT)
        self.wait_ready()

    def wait_ready(self, timeout=15.0):
        marker = f"{READY_TAG} {self._start_id}"
        return self.wait_for_log(lambda log: marker in log.splitlines(), "SUBACK QoS 1", timeout)

    def wait_for_log(self, predicate, description, timeout=10.0):
        deadline = time.monotonic() + timeout
        while True:
            code = self.proc.poll()
            if code is not None:
                pytest.fail(f"worker exited while waiting for {description}: exit={code}")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                pytest.fail(f"timeout waiting for {description} after {timeout}s")
            raw = self.log_path.read_bytes()[self._log_offset:] if self.log_path.exists() else b""
            # Chỉ đọc bản ghi đã ghi trọn dòng; không nhận nhầm marker/log của lần start trước.
            log = raw.rpartition(b"\n")[0].decode("utf-8", errors="replace") + "\n"
            if predicate(log):
                return log
            time.sleep(min(0.05, remaining))

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=10)
        if self._out is not None:
            self._out.close()
            self._out = None
        if self.log_path.exists():
            self.log = self.log_path.read_bytes().decode("utf-8", errors="replace")
        return self.log


def test_readiness_waits_for_current_start_marker(tmp_path, monkeypatch):
    w = Worker(1883, "unused", tmp_path / "worker.log")
    w.proc = Mock()
    w.proc.poll.return_value = None
    w._start_id = "current"
    w.log_path.write_bytes(f"{READY_TAG} previous\n".encode())
    elapsed = [0.0]

    def advance(seconds):
        elapsed[0] += seconds
        w.log_path.write_bytes(f"{READY_TAG} previous\n{READY_TAG} current\n".encode())

    monkeypatch.setattr(time, "monotonic", lambda: elapsed[0])
    monkeypatch.setattr(time, "sleep", advance)
    assert f"{READY_TAG} current" in w.wait_ready(timeout=0.2)
    assert elapsed[0] > 0             # marker cũ không được coi là ready


def test_readiness_times_out_on_old_log(tmp_path, monkeypatch):
    w = Worker(1883, "unused", tmp_path / "worker.log")
    w.proc = Mock()
    w.proc.poll.return_value = None
    w._start_id = "current"
    old = f"{READY_TAG} current\n".encode()
    w.log_path.write_bytes(old)
    w._log_offset = len(old)         # kể cả marker trùng trong log cũ cũng không được đọc lại
    elapsed = [0.0]
    monkeypatch.setattr(time, "monotonic", lambda: elapsed[0])
    monkeypatch.setattr(time, "sleep", lambda seconds: elapsed.__setitem__(0, elapsed[0] + seconds))
    with pytest.raises(pytest.fail.Exception, match="timeout waiting for SUBACK QoS 1"):
        w.wait_ready(timeout=0.2)
    assert elapsed[0] == pytest.approx(0.2)


def test_readiness_detects_worker_exit(tmp_path):
    w = Worker(1883, "unused", tmp_path / "worker.log")
    w.proc = Mock()
    w.proc.poll.return_value = 17
    w._start_id = "current"
    w.log_path.write_bytes(f"{READY_TAG} current\n".encode())
    with pytest.raises(pytest.fail.Exception, match="worker exited.*SUBACK QoS 1: exit=17"):
        w.wait_ready()


@pytest.fixture()
def worker(broker, database_url, db, tmp_path):
    w = Worker(broker, database_url, tmp_path / "worker.log")
    yield w
    w.stop()


def publish(port, messages, client_id=None):
    import paho.mqtt.client as mqtt
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id or f"pub-{uuid.uuid4().hex[:8]}",
                    protocol=mqtt.MQTTv311)
    c.connect("127.0.0.1", port)
    c.loop_start()
    for topic, body, retain in messages:
        c.publish(topic, body if isinstance(body, (bytes, str)) else json.dumps(body), qos=1, retain=retain).wait_for_publish()
    c.loop_stop()
    c.disconnect()


def msg(device="A-01", building="BLD-A", metric="power_kw", value=5, **extra):
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    p = {"schema_version": "1.0", "message_id": str(uuid.uuid4()), "building_id": building, "device_id": device,
         "event_time": now, "metric": metric, "value": value}
    p.update(extra)
    return p


def topic(p):
    return f"campus/v1/{p['building_id']}/{p['device_id']}/readings"


def wait_for(engine, sql, expected, timeout=10.0):
    end = time.time() + timeout
    got = None
    while time.time() < end:
        with engine.connect() as c:
            got = c.execute(text(sql)).scalar()
        if got == expected:
            return got
        time.sleep(0.2)
    return got


def test_live_valid_duplicate_conflict_and_invalid(worker, broker, engine):
    worker.start()
    ok = msg(value=12)
    other = msg(device="B-01", building="BLD-B", value=3)
    publish(broker, [
        (topic(ok), ok, False), (topic(ok), ok, False),                         # duplicate
        (topic(ok), {**ok, "value": 13}, False),                                # MESSAGE_ID_CONFLICT
        (topic(other), other, False),
        (topic(ok), b'{"bad"', False),                                          # INVALID_JSON
        (topic(ok), {**msg(), "value": "5"}, False),                            # INVALID_VALUE
        ("campus/v1/BLD-B/A-01/readings", msg(), False),                        # TOPIC_MISMATCH
    ])
    assert wait_for(engine, "select count(*) from readings", 2) == 2
    assert wait_for(engine, "select count(*) from alerts", 1) == 1               # 12 kW > 10 kW, chỉ một lần
    assert wait_for(engine, f"select value from readings where message_id='{ok['message_id']}'", 12) == 12
    codes = ("MESSAGE_ID_CONFLICT", "INVALID_JSON", "INVALID_VALUE", "TOPIC_MISMATCH")
    # DB count của các bản tin đầu chưa chứng minh các reject cuối đã được xử lý.
    worker.wait_for_log(lambda log: all(f"reject {code} topic=" in log for code in codes),
                        "all conflict/invalid rejections")
    log = worker.stop()
    for code in codes:
        assert log.count(f"reject {code}") == 1, log
    # Thống kê chỉ in trong khối finally sau SIGTERM. Trên Windows Popen.terminate() kết thúc tiến trình ngay nên
    # khối finally không chạy; các assert DB và đếm "reject <CODE>" ở trên vẫn áp dụng mọi nền tảng.
    if sys.platform != "win32":
        assert "'duplicate': 1" in log and "'accepted': 2" in log, log


def test_live_unrepresentable_number_is_acked_and_does_not_block_other_devices(worker, broker, engine):
    # Trước đây số này ném decimal.InvalidOperation làm chết luồng mạng paho: worker ngừng nhận mọi thiết bị, và broker
    # gửi lại bản chưa ACK sau mỗi lần khởi động.
    worker.start()
    bad = msg(value=0)
    raw = json.dumps(bad).replace('"value": 0', '"value": 1e99999999999999999999')
    assert "1e99999999999999999999" in raw
    first = msg(device="B-01", building="BLD-B", value=3, event_time="2020-01-01T00:01:00Z")
    publish(broker, [(topic(bad), raw, False), (topic(first), first, False)])
    assert wait_for(engine, "select count(*) from readings where device_id='B-01'", 1) == 1
    worker.stop()
    worker.start()                                  # cùng MQTT_CLIENT_ID: bản chưa ACK sẽ được gửi lại ở đây
    second = msg(device="B-01", building="BLD-B", value=4, event_time="2020-01-01T00:02:00Z")
    publish(broker, [(topic(second), second, False)])
    assert wait_for(engine, "select count(*) from readings where device_id='B-01'", 2) == 2
    assert wait_for(engine, "select count(*) from readings", 2) == 2                # bản lỗi không được ghi
    log = worker.stop()
    assert log.count("reject INVALID_VALUE") == 1, log                              # đã ACK nên không bị gửi lại


def test_live_unexpected_error_is_acked_and_does_not_block_other_devices(worker, broker, engine):
    # Quyết định 6 (issue #53): faulty_worker.py chạy worker thật nhưng ném RuntimeError chứa payload cho A-02.
    worker.args = [str(FAULTY_WORKER), "A-02"]
    worker.start()
    bad = msg(device="A-02", value=4)
    first = msg(device="B-01", building="BLD-B", value=3, event_time="2020-01-01T00:01:00Z")
    publish(broker, [(topic(bad), bad, False), (topic(first), first, False)])
    assert wait_for(engine, "select count(*) from readings where device_id='B-01'", 1) == 1
    worker.stop()
    worker.start()                                  # cùng MQTT_CLIENT_ID: bản chưa ACK sẽ được gửi lại ở đây
    second = msg(device="B-01", building="BLD-B", value=4, event_time="2020-01-01T00:02:00Z")
    publish(broker, [(topic(second), second, False)])
    assert wait_for(engine, "select count(*) from readings where device_id='B-01'", 2) == 2
    assert wait_for(engine, "select count(*) from readings", 2) == 2                # bản lỗi không được ghi
    log = worker.stop()
    assert log.count(f"unexpected RuntimeError topic={topic(bad)}") == 1, log       # đã ACK nên không bị gửi lại
    assert bad["message_id"] not in log and "schema_version" not in log


def test_live_ack_error_reconnects_and_redelivery_is_duplicate(worker, broker, engine):
    # Lệnh ACK đầu tiên của A-02 ném ngoại lệ sau khi đã commit: worker phải nối lại, broker gửi lại, không ghi lần hai.
    worker.args = [str(FAULTY_WORKER), "A-02", "ack"]
    worker.start()
    bad = msg(device="A-02", value=12)
    publish(broker, [(topic(bad), bad, False)])
    marker = f"WORKER_TEST_REDELIVERY {worker._start_id} duplicate_acknowledged"
    ready = f"{READY_TAG} {worker._start_id}"
    worker.wait_for_log(lambda log: marker in log.splitlines() and log.splitlines().count(ready) >= 2,
                        "redelivery duplicate ACK and second SUBACK", timeout=20)
    good = msg(device="B-01", building="BLD-B", value=3)
    publish(broker, [(topic(good), good, False)])
    assert wait_for(engine, "select count(*) from readings where device_id='B-01'", 1) == 1
    assert wait_for(engine, "select count(*) from readings where device_id='A-02'", 1) == 1
    assert wait_for(engine, "select count(*) from alerts", 1) == 1
    log = worker.stop()
    assert log.count("subscribe campus/") == 2, log
    assert log.splitlines().count(marker) == 1, log
    assert log.count(f"unexpected RuntimeError topic={topic(bad)}") == 1, log
    assert bad["message_id"] not in log and "schema_version" not in log
    if sys.platform != "win32":                     # thống kê chỉ in khi dừng bằng SIGTERM (xem test đầu tiên)
        assert "'duplicate': 1" in log and "'accepted': 2" in log and "unexpected_failures=1" in log, log


def test_live_ack_error_return_reconnects_and_redelivery_is_duplicate(worker, broker, engine):
    # MQTT_ERR_NO_CONN must be treated like an ACK exception: disconnect, reconnect, broker redelivery, dedup.
    worker.args = [str(FAULTY_WORKER), "A-02", "ack-return"]
    worker.start()
    bad = msg(device="A-02", value=12)
    publish(broker, [(topic(bad), bad, False)])
    marker = f"WORKER_TEST_REDELIVERY {worker._start_id} duplicate_acknowledged"
    ready = f"{READY_TAG} {worker._start_id}"
    worker.wait_for_log(lambda log: marker in log.splitlines() and log.splitlines().count(ready) >= 2,
                        "redelivery duplicate ACK and second SUBACK", timeout=20)
    good = msg(device="B-01", building="BLD-B", value=3)
    publish(broker, [(topic(good), good, False)])
    assert wait_for(engine, "select count(*) from readings where device_id='B-01'", 1) == 1
    assert wait_for(engine, "select count(*) from readings where device_id='A-02'", 1) == 1
    assert wait_for(engine, "select count(*) from alerts", 1) == 1
    log = worker.stop()
    assert log.count("subscribe campus/") == 2, log
    assert log.splitlines().count(marker) == 1, log
    assert f"ACK thất bại mã=4 topic={topic(bad)}" in log, log
    assert bad["message_id"] not in log and "schema_version" not in log
    if sys.platform != "win32":
        assert "'duplicate': 1" in log and "'accepted': 2" in log and "unexpected_failures=1" in log, log


def test_live_message_sent_while_worker_down_is_delivered_after_restart(worker, broker, engine):
    worker.start()
    first_start = worker._start_id
    worker.stop()                                   # broker giữ session bền theo MQTT_CLIENT_ID cố định
    m = msg(device="B-01", building="BLD-B", value=2)
    publish(broker, [(topic(m), m, False)])
    assert wait_for(engine, "select count(*) from readings", 0, timeout=1.5) == 0
    worker.start()
    assert worker._start_id != first_start
    assert wait_for(engine, "select count(*) from readings", 1) == 1


def test_live_db_error_is_not_acked_and_broker_redelivers_after_reconnect(worker, broker, engine):
    # Quyết định 2: lỗi DB -> không ACK, ngắt rồi nối lại sau RETRY_DELAY_SECONDS, broker gửi lại; ghi đúng một lần.
    # Worker khóa dòng devices (FOR UPDATE); test giữ ACCESS EXCLUSIVE trên devices nên truy vấn của worker vượt
    # statement_timeout và ném lỗi DB. Log worker in ASCII để parent đọc được trên mọi locale.
    worker.env.update(DB_STATEMENT_TIMEOUT_MS="300", PYTHONIOENCODING="ascii:backslashreplace")
    worker.start()
    m = msg(device="B-01", building="BLD-B", value=2)
    with engine.connect() as locker:
        tx = locker.begin()
        locker.execute(text("LOCK TABLE devices IN ACCESS EXCLUSIVE MODE"))
        publish(broker, [(topic(m), m, False)])
        time.sleep(1.5)                             # đủ cho lần xử lý đầu vượt timeout 300 ms
        tx.rollback()
    assert wait_for(engine, "select count(*) from readings", 1, timeout=20) == 1
    time.sleep(1.0)                                 # không có lần ghi thứ hai
    with engine.connect() as c:
        assert c.execute(text(f"select count(*) from readings where message_id='{m['message_id']}'")).scalar() == 1
        assert c.execute(text("select count(*) from readings")).scalar() == 1
    log = worker.stop()
    assert "QueryCanceled" in log, log              # lần đầu thật sự lỗi DB, không phải xử lý ngay


def test_live_retained_message_rejected_on_subscribe(worker, broker, engine):
    m = msg(value=4)
    publish(broker, [(topic(m), m, True)])           # lưu retained trước khi worker subscribe
    worker.start()
    worker.wait_for_log(lambda log: "reject RETAINED_MESSAGE topic=" in log, "retained rejection")
    assert wait_for(engine, "select count(*) from readings", 0, timeout=2.0) == 0
    worker.stop()


def test_live_disabled_rejects_new_reading_and_history_remains(worker, broker, engine, client):
    worker.start()
    before = msg(value=12, event_time="2020-01-01T00:01:00Z")
    publish(broker, [(topic(before), before, False)])
    assert wait_for(engine, "select count(*) from readings", 1) == 1
    assert wait_for(engine, "select count(*) from alerts", 1) == 1
    with engine.begin() as connection:
        connection.execute(text("UPDATE devices SET enabled=false WHERE device_id='A-01'"))
        seen = connection.execute(text("SELECT last_seen, latest_event_time FROM devices WHERE device_id='A-01'")).one()
    rejected = msg(value=25, event_time="2020-01-01T00:02:00Z")
    publish(broker, [(topic(rejected), rejected, False)])
    # A valid message on another device provides a processing barrier on this worker.
    barrier = msg(device="B-01", building="BLD-B", value=3, event_time="2020-01-01T00:03:00Z")
    publish(broker, [(topic(barrier), barrier, False)])
    assert wait_for(engine, "select count(*) from readings", 2) == 2
    log = worker.stop()
    assert "reject DEVICE_DISABLED" in log
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM alerts")).scalar_one() == 1
        assert connection.execute(text("SELECT last_seen, latest_event_time FROM devices WHERE device_id='A-01'")).one() == seen
    response = client.get('/api/v1/devices/A-01/readings', params={
        'metric': 'power_kw', 'start': '2020-01-01T00:00:00Z', 'end': '2020-01-01T00:04:00Z'})
    assert response.status_code == 200
    assert [row['message_id'] for row in response.json()['data']] == [before['message_id']]
